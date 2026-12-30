"""Track and weather from the game to the saved laps (ADR-0020)."""

from __future__ import annotations

from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.sources.base import ScoringSample, SessionInfo, TelemetrySample, TrackState
from coach_lmu.sources.lmu_native import LmuNativeSource
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage.recording import RecordingWriter, read_all
from lmu_fake import FakeLmu


def test_the_game_values_are_recorded_when_they_change(tmp_path):
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=4.0))
    game = FakeLmu()
    game.write_session(next(e for e in syn.events if isinstance(e, SessionInfo)))
    si = game.obj.scoring.scoringInfo
    si.mTrackTemp, si.mAmbientTemp, si.mTrackGripLevel = 36.0, 19.0, 2
    src = LmuNativeSource(open_view=game.view, open_waiter=None, monotonic=lambda: 0.0)
    src.open()
    out, n = [], 0
    for ev in syn.events:
        if isinstance(ev, TelemetrySample):
            game.write_telemetry(ev)
        elif isinstance(ev, ScoringSample):
            n += 1
            game.write_scoring(ev)
            si.mTrackTemp = 36.0 + 0.01 * n                            # drift: no record
            si.mTrackGripLevel = 2 if n < 6 else 3 if n < 10 else 77
        else:
            continue
        out += src.read()
    got = [e for e in out if isinstance(e, TrackState)]
    assert [e.grip for e in got] == [2, 3, None]                       # an unknown level is not guessed
    path = tmp_path / "a.clmu"
    with RecordingWriter(path, {}) as w:
        for e in got:
            w.write(e)
    assert read_all(path)[1] == got


def test_each_lap_has_its_own_conditions(tmp_path):
    from coach_lmu.storage import db as D
    events, seen = [], set()
    for e in SyntheticSource(SyntheticScenario(laps=("out",) + ("flying",) * 4)).events:
        if isinstance(e, TelemetrySample) and e.lap_number not in seen:
            seen.add(e.lap_number)
            events.append(TrackState(min(4, len(seen)), 30.0 + len(seen), 20.0, 0.0, 0.0, 0.0, 0.0))
        events.append(e)
    (ka,) = analyze(events, load_defaults()).keys
    traces = [lap.trace for lap in ka.valid_laps]
    temps = [t.meta["track"]["temp"] for t in traces]
    assert len(traces) >= 3 and temps == sorted(set(temps))
    cls = next(c for c in vars(D).values() if hasattr(c, "traces_by_session"))
    db = cls(tmp_path / "x.db")
    db.conn.execute("PRAGMA foreign_keys = OFF")
    db.save_traces(1, "k", traces)
    row = db.conn.execute("SELECT track FROM lap_traces").fetchone()
    assert '"grip"' in row[0]
    assert [t.meta["track"] for t in db.prior_traces("k", 9)] == [t.meta["track"] for t in traces]
    db.close()


def test_an_old_recording_has_temperatures_but_no_grip():
    (ka,) = analyze(SyntheticSource(SyntheticScenario()).events, load_defaults()).keys
    t = ka.valid_laps[0].trace.meta["track"]
    assert t["grip"] is None and t["temp"] == 30.0 and t["wet"] == 0.0
