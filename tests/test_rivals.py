"""ADR-0013: the fastest driver with the same car as the reference, braking target in steps."""

from __future__ import annotations

import copy
import json
import queue
from dataclasses import replace

import numpy as np
import pytest

from coach_lmu.cli import _analyze_session, follows_fastest
from coach_lmu.coaching.session_plan import coach
from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.core.live import LiveReference
from coach_lmu.core.metrics import CornerMetrics
from coach_lmu.core.rivals import (BRAKE_MISMATCH, GAPS, LOW_RATE, NOT_OFFICIAL, RIVAL_LABEL, RivalLaps,
                                   step_targets, trace_of)
from coach_lmu.live_pipeline import RivalWorker, make_analyze_fn
from coach_lmu.sources.base import RivalFrame, RivalLap, ScoringSample, SessionInfo, TelemetrySample
from coach_lmu.sources.lmu_native import LmuNativeSource
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage import paths
from coach_lmu.storage.db import Database
from coach_lmu.storage.recording import RecordingWriter, read_all
from lmu_fake import AI_ID, FakeLmu

CFG = load_defaults()
# the driver brakes 20 m early and 8 km/h slow in every corner; the other one does not
SLOW = tuple((lap, c, 20.0, -8.0) for lap in range(6) for c in range(1, 7))


@pytest.fixture(scope="module")
def me():
    return SyntheticSource(SyntheticScenario(corner_offsets=SLOW)).events


@pytest.fixture(scope="module")
def fast():
    return SyntheticSource(SyntheticScenario(seed=11)).events


def _frames(events, car=3, every=2, edit=lambda s: s):
    n = 0
    for ev in events:
        if isinstance(ev, TelemetrySample):
            n += 1
            if n % every == 0:
                yield RivalFrame(car, "Synthetic GT3", "Medium", edit(ev), None)
        elif isinstance(ev, ScoringSample):
            yield RivalFrame(car, "Synthetic GT3", "Medium", None, edit(ev))


def _build(events, **kw):
    b = RivalLaps(CFG)
    b.on_session(next(e for e in events if isinstance(e, SessionInfo)))
    return b, [lap for f in _frames(events, **kw) if (lap := b.on_frame(f)) is not None]


@pytest.fixture(scope="module")
def rival_laps(fast):
    return _build(fast)[1]


def test_laps_of_another_car_match_its_own_analysis(fast, rival_laps):
    ka = analyze(fast, CFG).keys[0]
    assert rival_laps and [r.lap_time for r in rival_laps] == sorted((r.lap_time for r in rival_laps), reverse=True)
    best = trace_of(rival_laps[-1])
    assert best.lap_time == pytest.approx(ka.reference.lap_time, abs=1e-6)
    from coach_lmu.core.metrics import lap_metrics
    got = lap_metrics(best, ka.corners, CFG["metrics"], CFG["corners"]["smoothing_m"])
    for g, s in zip(got, ka.corner_summaries):       # at half the rate, still within the accepted tolerances
        assert g.brake_point == pytest.approx(s.ref.brake_point, abs=3.0)
        assert g.vmin_kmh == pytest.approx(s.ref.vmin_kmh, abs=1.0)


def test_poor_data_is_never_a_reference(fast):
    b, laps = _build(fast, every=10)                                  # 10 Hz
    assert not laps and b.stats[LOW_RATE]
    b, laps = _build(fast, edit=lambda s: replace(s, brake=float(int(s.elapsed_time * 2) % 2))
                     if isinstance(s, TelemetrySample) else s)        # pedals that do not match the car
    assert not laps and b.stats[BRAKE_MISMATCH]
    b, laps = _build(fast, edit=lambda s: replace(s, count_lap_flag=1, best_lap_time=1.0)
                     if isinstance(s, ScoringSample) else s)          # the game does not count the lap
    assert not laps and b.stats[NOT_OFFICIAL]
    # half a second of repeated positions in every lap (network hiccup)
    frozen = {}

    def freeze(s):
        if not isinstance(s, TelemetrySample):
            return s
        if s.elapsed_time % 20 < 0.5:
            f = frozen.setdefault(int(s.elapsed_time // 20), s)
            return replace(s, pos_x=f.pos_x, pos_y=f.pos_y, pos_z=f.pos_z)
        return s
    b, laps = _build(fast, edit=freeze)
    assert not laps and b.stats[GAPS]


def test_recording_round_trip(tmp_path, rival_laps):
    p = tmp_path / "r.clmu"
    with RecordingWriter(p, {}) as w:
        w.write(rival_laps[0])
    info, (lap,) = read_all(p)
    assert not info.truncated and lap.lap_time == rival_laps[0].lap_time
    assert all(np.array_equal(lap.channels[c], v) for c, v in rival_laps[0].channels.items())


def test_reference_is_the_faster_driver_and_targets_move_by_small_steps(me, rival_laps):
    events = [*me, *rival_laps]
    own = analyze(events, CFG).keys[0]
    ka = analyze(events, CFG, follow_fastest=True).keys[0]
    assert not own.rival and own.reference_source != RIVAL_LABEL
    assert ka.rival and ka.reference_source == RIVAL_LABEL
    assert ka.reference.lap_time < ka.own_best.lap_time == own.reference.lap_time
    assert not any(lap.is_reference for lap in ka.laps)
    ref = LiveReference.build("k", ka.reference, ka.corners, [s.ref for s in ka.corner_summaries], 50.0, ka.targets)
    for live, s, o in zip(ref.corners, ka.corner_summaries, own.corner_summaries):
        mine = [lap.metrics[s.corner.number - 1].brake_point for lap in ka.valid_laps]
        assert s.ref.brake_point - np.mean(mine) > 12                 # the other driver brakes much later ...
        assert min(mine) < live.brake_point <= max(mine) + 5.0        # ... but the beep moves by one step
        assert live.vmin_kmh < s.ref.vmin_kmh
        assert s.vmin_best == pytest.approx(o.vmin_best, abs=0.5)     # "your best" is still yours
    assert ka.ideal.time == pytest.approx(own.ideal.time, abs=0.1)


def test_advice_is_a_step_and_names_the_faster_driver(me, rival_laps):
    ka = analyze([*me, *rival_laps], CFG, follow_fastest=True).keys[0]
    co = coach(ka, CFG)
    later = [a for a in co.advice.values() if a.kind.name == "BRAKE_LATER"]
    assert later and all(a.amount <= 5.0 for a in later)
    assert all("stacca 5 m più tardi: il più veloce stacca" in a.text and "dopo di te" in a.text for a in later)
    assert "tuo giro migliore" not in "".join(a.text for a in co.advice.values())


def test_slower_driver_or_other_car_changes_nothing(fast, me):
    slow = _build(me)[1]
    ka = analyze([*fast, *slow], CFG, follow_fastest=True).keys[0]
    assert not ka.rival and ka.targets is None
    other = [replace(lap, vehicle_model="Another", lap_time=10.0) for lap in slow]
    assert not analyze([*fast, *other], CFG, follow_fastest=True).keys[0].rival


def _m(brake, t, vmin=100.0):
    return CornerMetrics(1, brake_point=brake, segment_time=t, vmin_kmh=vmin)


def test_step_moves_on_only_after_it_works():
    r = CFG["rivals"]
    rival = _m(520.0, 9.0, 112.0)
    base = [_m(500.0, 10.0)] * 3
    assert step_targets(rival, base, r, 5.0) == (505.0, 104.0)
    # tried later, but the corner got slower: same target
    assert step_targets(rival, base + [_m(506.0, 10.6)] * 2, r, 5.0)[0] == 505.0
    # done once: still the same; done twice: next step
    assert step_targets(rival, base + [_m(505.0, 9.95)], r, 5.0)[0] == 505.0
    assert step_targets(rival, base + [_m(505.0, 9.95)] * 2, r, 5.0)[0] == 510.0
    # never beyond the other driver, and not towards one who is slower in this corner
    assert step_targets(rival, [_m(518.0, 9.5)] * 3, r, 5.0)[0] == 520.0
    assert step_targets(_m(520.0, 11.0), base, r, 5.0) == (500.0, 100.0)


def test_native_source_reads_only_the_same_model(fast):
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=10.0))
    game = FakeLmu()
    game.write_session(next(e for e in syn.events if isinstance(e, SessionInfo)))
    other = game.as_rival()
    now = [0.0]

    def run(model):
        game.obj.telemetry.telemInfo[0].mVehicleModel = model
        src = LmuNativeSource(open_view=game.view, open_waiter=None, monotonic=lambda: now[0], rival_max_cars=4)
        src.open()
        out = src.read()
        for ev in syn.events:
            if isinstance(ev, TelemetrySample):
                game.write_telemetry(ev)
                other.write_telemetry(replace(ev, pos_x=ev.pos_x + 7.0, brake=0.5))
                now[0] += 0.01
                out += src.read()
            elif isinstance(ev, ScoringSample):
                game.write_scoring(ev)
                other.write_scoring(replace(ev, lap_dist=ev.lap_dist + 7.0))
        return [e for e in out if isinstance(e, RivalFrame)], [e for e in out if isinstance(e, TelemetrySample)]

    frames, mine = run(b"Synthetic GT3")
    tel = [f.telemetry for f in frames if f.telemetry]
    assert {f.car for f in frames} == {AI_ID}
    assert len(mine) / 2 == pytest.approx(len(tel), rel=0.1)          # 50 Hz against 100
    assert all(s.brake == 0.5 for s in tel) and not all(s.brake == 0.5 for s in mine)
    assert any(f.scoring for f in frames)
    assert run(b"Another car")[0] == []


def test_live_pipeline_swaps_to_the_faster_driver(me, fast, tmp_path):
    out: queue.Queue = queue.Queue()
    logs = []
    w = RivalWorker(CFG, [out], logs.append)
    w.frames.put(next(e for e in fast if isinstance(e, SessionInfo)))
    w.frames = queue.Queue()
    w.frames.put(next(e for e in fast if isinstance(e, SessionInfo)))
    for f in _frames(fast):
        w.frames.put(f)
    w.start()
    w.stop()
    w.join(60)
    laps = list(out.queue)
    assert w.error is None and laps and "giri usabili" in logs[0]
    follow = [True]
    fn = make_analyze_fn(copy.deepcopy(CFG), None, follow=lambda: follow[0])
    assert RIVAL_LABEL in fn([*me, *laps]).text
    follow[0] = False
    assert RIVAL_LABEL not in fn([*me, *laps]).text


def test_saved_and_used_in_the_next_session(me, rival_laps):
    paths.ensure_dirs()
    files = []
    for i, extra in enumerate((rival_laps, [])):
        p = paths.recordings_dir() / f"s{i}.clmu"
        with RecordingWriter(p, {}) as w:
            for ev in [*me, *extra]:
                w.write(ev)
        files.append(p)
    assert follows_fastest()                                          # default choice
    first = _analyze_session(str(files[0]))
    second = _analyze_session(str(files[1]))
    assert first[1].keys[0].rival and second[1].keys[0].rival         # seen yesterday, used today
    assert second[1].keys[0].reference.lap_time == pytest.approx(rival_laps[-1].lap_time)
    (paths.data_dir() / "overlay.json").write_text(json.dumps({"reference": "self"}))
    assert not _analyze_session(str(files[1]))[1].keys[0].rival
    db = Database(paths.database_path())
    assert db.conn.execute("SELECT COUNT(*) FROM rival_laps").fetchone()[0] == 1
    db.close()
