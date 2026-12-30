"""Warm-up laps never move the braking points (ADR-0024). Here with the real default, not the one of conftest."""

from __future__ import annotations

from dataclasses import replace

import pytest

from coach_lmu import engineer as E
from coach_lmu.coaching.radio import Radio, TrialStatus
from coach_lmu.config import load_defaults
from coach_lmu.core import lap_filter as F
from coach_lmu.core.analysis import analyze
from coach_lmu.core.lap_filter import LapStatus, mark_warm_up
from coach_lmu.core.progress import progress
from coach_lmu.live_pipeline import make_analyze_fn, trial_status
from coach_lmu.sources.base import TelemetrySample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage.db import Database

CFG = load_defaults.__wrapped__()


def drive(*laps, seed=397):
    src = SyntheticSource(SyntheticScenario(laps=laps, seed=seed))
    return src, analyze(src.events, CFG).keys[0]


@pytest.fixture(scope="module")
def nine():
    return drive("out", *["flying"] * 8, "in")


def test_the_default_is_four():
    assert CFG["lap_filter"]["warmup_laps"] == 4


def marked(*reasons, session=1):
    laps = [(session, LapStatus(list(r))) for r in reasons]
    mark_warm_up(laps, 4)
    return [F.WARM_UP in st.reasons for _, st in laps]


def test_four_laps_after_every_exit_from_the_pits():
    ok, out, cut, into = (), (F.OUT_LAP,), (F.INVALID,), (F.IN_LAP,)
    assert marked(out, ok, cut, ok, ok, ok, into, out, ok, ok, ok, ok, ok) == \
        [False, True, True, True, True, False, False, False, True, True, True, True, False]
    assert marked(ok, ok, ok, ok, ok) == [True] * 4 + [False]                    # a race start: no lap out
    assert marked((F.INCOMPLETE,), ok, ok, ok, ok, ok) == [False] + [True] * 4 + [False]
    laps = [(s, LapStatus()) for s in (1, 1, 1, 1, 1, 2)]                        # a new session starts again
    mark_warm_up(laps, 4)
    assert [F.WARM_UP in st.reasons for _, st in laps] == [True] * 4 + [False, True]


def test_out_warm_cut_and_in_laps_are_not_in_the_reference():
    _, ka = drive("out", *["flying"] * 4, "flying", "invalid", "flying", "in")
    assert [lap.raw.index for lap in ka.valid_laps] == [5, 7]
    assert [lap.raw.index for lap in ka.warm_up_laps] == [1, 2, 3, 4]
    assert ka.reference.lap_time == min(lap.lap_time for lap in ka.valid_laps)
    assert ka.n_valid_total == 2


def test_only_warm_up_laps_give_no_reference():
    src, ka = drive("out", *["flying"] * 3)
    assert ka.reference is None and not ka.valid_laps
    b = make_analyze_fn(CFG, None)(src.events)
    assert b.ref is None and "4 giri" in b.text


def _save(db, path, ka):
    class Info:
        source, track_name, track_length = "synthetic", ka.key.track, 4000.0
        vehicle_name = vehicle_class = "x"
        session, front_compound, game_version = 1, "", 0

    class Lap:
        sector1 = sector2 = lap_time = 0.0
        invalidated = False

        def __init__(self, raw):
            self.session, self.lap_number = raw.game_session, raw.lap_number + 1      # as in the real recordings

    class Summary:
        sessions, laps, telemetry_hz = [Info], [Lap(lap.raw) for lap in ka.laps], 100.0
    sid = db.add_session(path, Summary)
    db.save_traces(sid, ka.key.as_id(), [lap.trace for lap in ka.valid_laps], [lap.trace for lap in ka.warm_up_laps])
    return sid


@pytest.mark.parametrize("old", [False, True])
def test_saved_laps_old_and_new(tmp_path, nine, old):
    db = Database(":memory:")
    ka = nine[1]
    key = ka.key.as_id()
    _save(db, tmp_path / "a", ka)
    if old:                                                  # as the versions before stored them
        db.conn.execute("UPDATE lap_traces SET warm = NULL")
    want = [lap.raw.lap_number for lap in ka.valid_laps]
    assert [t.meta["lap_number"] for t in db.prior_traces(key, 99)] == want
    assert [t.meta["lap_number"] for t in db.traces_by_session(key)[0][2]] == want
    assert len(db.traces_by_session(key, warm=True)[0][2]) == len(want) + 4
    assert db.conn.execute("SELECT COUNT(*) FROM lap_traces").fetchone()[0] == len(want) + 4       # nothing deleted
    db.close()


def test_a_record_in_the_warm_up_stays_a_record(tmp_path, nine):
    db = Database(":memory:")
    ka = nine[1]
    ka.warm_up_laps[1].trace.lap_time, before = 10.0, ka.warm_up_laps[1].trace.lap_time
    try:
        _save(db, tmp_path / "a", ka)
    finally:
        ka.warm_up_laps[1].trace.lap_time = before
    key = ka.key.as_id()
    p = progress(db.traces_by_session(key, warm=True), [], CFG).points[0]
    assert p.best == 10.0 and p.typical > 60 and p.n == len(ka.valid_laps)
    v = E.load(db, CFG, key)
    assert v.report.best > 60 and v.report.laps == len(ka.valid_laps)
    db.close()


def test_engineer_with_only_warm_up_laps(tmp_path):
    db = Database(":memory:")
    _, ka = drive("out", *["flying"] * 3)
    _save(db, tmp_path / "a", ka)
    assert E.load(db, CFG).report is None
    db.close()


def test_the_radio_waits_for_the_tyres(tmp_path, nine):
    db = Database(":memory:")
    src, ka = nine
    sid = _save(db, tmp_path / "a", ka)
    db.add_trial(ka.key.as_id(), sid, corner=2, name="Curva 2", kind="early_brake", metric="brake_point", direction=1, step=5.0,
                 current=600.0, chained=False, phase="", title="t", reason="r", action="a", prediction="p")
    left = []
    for n in range(0, 7):                                    # after each lap
        ev = [e for e in src.events if not (isinstance(e, TelemetrySample) and e.lap_number > ka.laps[n].raw.lap_number + 1)]
        cut = next(i for i, e in enumerate(ev) if isinstance(e, TelemetrySample) and e.lap_number == ka.laps[n].raw.lap_number + 1)
        st = trial_status(db, analyze(ev[:cut + 5], CFG).keys[0], CFG, {})
        left.append((st.lap - ka.laps[0].raw.lap_number, st.warm_left, st.laps))
    assert left == [(0, 4, 0), (1, 3, 0), (2, 2, 0), (3, 1, 0), (4, 0, 0), (5, 0, 1), (6, 0, 2)]
    db.close()


def test_radio_is_silent_until_the_last_warm_up_lap():
    r = Radio(CFG)
    r.status = TrialStatus({"id": 1}, 0, lap=1, warm_left=3)
    assert [r._warm(lap) for lap in (2, 3, 4, 5)] == [True, True, True, False]
    r.status = replace(r.status, lap=6, warm_left=0)
    assert not r._warm(7)


def test_a_recording_started_on_track_goes_on_with_warm_tyres():
    def run(first_lap, *first):
        laps = [(1, LapStatus(list(r))) for r in (first, (), ())]
        mark_warm_up(laps, 4, first_lap)
        return [F.WARM_UP in st.reasons for _, st in laps]
    assert run(18, F.INCOMPLETE) == [False, False, False]
    assert run(18, F.OUT_LAP, F.INCOMPLETE) == [False, True, True]                # out of the pits: cold
    assert run(3, F.INCOMPLETE) == [False, True, True]


def test_a_session_restarted_in_the_game_is_saved(tmp_path, nine):
    from coach_lmu.core.session_summary import summarize
    from coach_lmu.sources.base import SessionInfo
    events = nine[0].events
    last = max(e.elapsed_time for e in events if isinstance(e, TelemetrySample)) + 10
    again = [replace(e, elapsed_time=e.elapsed_time + last) if isinstance(e, TelemetrySample) else
             replace(e, current_et=e.current_et + last) if hasattr(e, "current_et") else e
             for e in events if not isinstance(e, SessionInfo)]
    both = list(events) + again
    db = Database(":memory:")
    sid = db.add_session(tmp_path / "a", summarize(both))
    ka = analyze(both, CFG).keys[0]
    assert len(ka.valid_laps) == 2 * len(nine[1].valid_laps)
    db.save_traces(sid, ka.key.as_id(), [lap.trace for lap in ka.valid_laps], [lap.trace for lap in ka.warm_up_laps])
    assert len(db.traces_by_session(ka.key.as_id())[0][2]) == len(ka.valid_laps)  # neither run hides the other
    db.close()


def test_recordings_one_after_the_other_are_one_outing(tmp_path, nine):
    db = Database(":memory:")
    ka = nine[1]
    ids = [_save(db, tmp_path / n, ka) for n in "abc"]
    for sid, when in zip(ids, ("2026-12-29 10:00:00", "2026-12-30 10:00:00", "2026-12-30 10:20:00")):
        db.conn.execute("UPDATE sessions SET recorded_at=? WHERE id=?", (when, sid))
    n = len(ka.valid_laps)
    assert E.load(db, CFG).report.laps == 2 * n                                   # not the day before
    db.add_trial(ka.key.as_id(), ids[1], corner=2, name="Curva 2", kind="early_brake", metric="brake_point", direction=1, step=5.0,
                 current=600.0, chained=False, phase="", title="t", reason="r", action="a", prediction="p")
    assert E.load(db, CFG).report.laps == n                                       # nor the laps before the trial
    db.close()
