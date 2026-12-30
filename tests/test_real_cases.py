"""Cases seen in the driver's recordings that the synthetic sessions did not have (examination of 30 December 2026)."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.core.live import Beep, LiveReference, LiveTracker
from coach_lmu.sources.base import ScoringSample, SessionInfo, TelemetrySample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource

CFG = load_defaults()
HUD = CFG["hud"]


@pytest.fixture(scope="module")
def session():
    src = SyntheticSource(SyntheticScenario())
    ka = analyze(src.events, CFG).keys[0]
    ref = LiveReference.build(ka.key.as_id(), ka.reference, ka.corners, [s.ref for s in ka.corner_summaries],
                              CFG["metrics"]["exit_speed_distance_m"])
    return src, ref


# --------------------------------------------------------------------------- 1. off the track and back


def _drive(ref: LiveReference, path: list[tuple[float, float, float]], lag_lap: int = 2):
    """One lap along ``path``: (distance, metres beside the line, speed m/s) at every 10 ms. Yields what the HUD gets."""
    tr = LiveTracker(HUD, CFG["metrics"], ref)
    dx, dz = np.gradient(ref.x), np.gradient(ref.z)
    n = np.hypot(dx, dz)
    tel = next(e for e in SyntheticSource(SyntheticScenario(laps=("flying",))).events if isinstance(e, TelemetrySample))
    row = next(e for e in SyntheticSource(SyntheticScenario(laps=("flying",))).events if isinstance(e, ScoringSample))
    for i, (d, side, v) in enumerate(path):
        t = 100.0 + i * 0.01
        at = lambda a: float(np.interp(d, ref.d, a))
        if i % 20 == 0:
            tr.on_scoring(replace(row, current_et=t, lap_dist=d, total_laps=lag_lap, track_length=ref.length))
        s = replace(tel, elapsed_time=t, lap_number=lag_lap, pos_x=at(ref.x) - at(dz / n) * side,
                    pos_z=at(ref.z) + at(dx / n) * side, vel_x=0.0, vel_y=0.0, vel_z=-v, brake=0.0)
        state, events = tr.on_sample(s)
        yield d, side, v, state, events


def _off_track(ref: LiveReference, where: float = 0.4) -> list[tuple[float, float, float]]:
    """Leaves the road, rolls back outside it for 10 s, comes back and finishes the lap."""
    out, d, start = [], 1.0, ref.length * where
    while d < start:
        out.append((d, 0.0, 45.0)); d += 0.45
    for k in range(300):
        out.append((d, 40.0 * k / 300, 20.0)); d += 0.2
    for _ in range(1000):
        out.append((d, 40.0, 15.0)); d -= 0.15
    for k in range(300):
        out.append((d, 40.0 * (1 - k / 300), 20.0)); d += 0.2
    while d < ref.length - 1:
        out.append((d, 0.0, 45.0)); d += 0.45
    return out


def test_after_an_off_the_distance_is_right_again_at_once(session):
    _, ref = session
    back, errs = None, []
    for i, (d, side, _v, st, _e) in enumerate(_drive(ref, _off_track(ref))):
        if side == 0.0 and d > ref.length * 0.4 + 5:
            back = i if back is None else back
            if i > back + 50:                                    # half a second on the road
                errs.append(abs(st.d - d))
    assert len(errs) > 1000 and max(errs) < 2.0


def test_no_beep_in_the_wrong_place_after_an_off(session):
    _, ref = session
    target = {c.number: c.brake_point for c in ref.corners}
    for where in (0.15, 0.4, 0.6, 0.8):
        heard = {}
        for d, side, v, _st, events in _drive(ref, _off_track(ref, where)):
            for e in events:
                if isinstance(e, Beep):
                    assert abs(d - (target[e.corner] - HUD["reaction_time_s"] * v)) <= 5.0, (where, e.corner)
                    heard[e.corner] = heard.get(e.corner, 0) + 1
        ahead = [c.number for c in ref.corners if c.brake_point is not None and c.brake_point > ref.length * where + 150]
        assert all(heard.get(n) == 1 for n in ahead), (where, heard)


def test_while_the_position_is_not_sure_there_is_no_delta(session):
    _, ref = session
    off = [st for _d, side, _v, st, _e in _drive(ref, _off_track(ref)) if side > 30.0]
    assert off and all(st.delta is None and st.count is None for st in off)


def test_a_clean_lap_is_never_unsure(session):
    src, ref = session
    path = [(d, 3.0, 45.0) for d in np.arange(1.0, ref.length - 1, 0.45)]
    assert all(st.delta is not None for *_, st, _e in _drive(ref, path))


# --------------------------------------------------------------------------- 2. laps the game does not count


def _cut(events, lap: int, cancelled: bool):
    """The game's own signal, as recorded: 2 -> 1 when the car goes wide, then back to 2 or no time for the lap."""
    out, started = [], None
    for e in events:
        if isinstance(e, ScoringSample):
            if e.total_laps == lap:
                started = e.current_et if started is None else started
                since = e.current_et - started
                e = replace(e, count_lap_flag=1 if since > 20 and (cancelled or since < 23) else 2)
            elif e.total_laps == lap + 1 and cancelled:
                e = replace(e, last_lap_time=-1.0, last_sector1=-1.0, last_sector2=-1.0)
        out.append(e)
    return out


@pytest.mark.parametrize("cancelled", [True, False])
def test_a_lap_cancelled_for_track_limits_is_left_out(cancelled):
    events = SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * 8))).events
    laps = {r.raw.lap_number: r for r in analyze(_cut(events, 6, cancelled), CFG).keys[0].laps}
    assert laps[5].valid and laps[7].valid
    assert laps[6].valid is not cancelled
    assert ("non valido" in " ".join(laps[6].status.reasons)) is cancelled


def test_the_lap_out_of_the_pits_keeps_its_own_reason():
    events = [replace(e, count_lap_flag=1, last_lap_time=-1.0) if isinstance(e, ScoringSample) and e.total_laps <= 1 else e
              for e in SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * 3))).events]
    out = analyze(events, CFG).keys[0].laps[0].status.reasons
    assert out and not any("non valido" in r for r in out)


def test_the_radio_hears_that_the_car_went_wide(session):
    _, ref = session
    tr = LiveTracker(HUD, CFG["metrics"], ref)
    seen = {}
    for e in _cut(SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * 3))).events, 2, False):
        if isinstance(e, SessionInfo):
            tr.on_session(e)
        elif isinstance(e, ScoringSample):
            tr.on_scoring(e)
        elif isinstance(e, TelemetrySample):
            seen.setdefault(e.lap_number, set()).add(tr.on_sample(e)[0].invalid)
    assert seen[2] == {False, True} and seen[1] == {False}


# --------------------------------------------------------------------------- 3. tyres fitted after the start


def test_the_game_says_the_compound_late():
    """At the start of a session LMU still names the default tyre: the right one comes later."""
    from lmu_fake import FakeLmu
    from test_lmu_native import Clock, make_source
    from coach_lmu.sources.base import Compound
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=5.0, compound="Wet"))
    fake, clock, out = FakeLmu(), Clock(), []
    fake.write_session(next(e for e in syn.events if isinstance(e, SessionInfo)))
    src = make_source([fake.view()], clock)
    for i, ev in enumerate(e for e in syn.events if isinstance(e, TelemetrySample)):
        if i == 100:
            fake.player_telem.mFrontTireCompoundName = fake.player_telem.mRearTireCompoundName = b"Medium"
        fake.write_telemetry(ev)
        clock.t += 0.01
        out += src.read()
    assert [e.front_compound for e in out if isinstance(e, SessionInfo)] == ["Wet"]      # still the same session
    assert [(e.front, e.rear) for e in out if isinstance(e, Compound)] == [("Medium", "Medium")]


def _fit(events, compound: str, at: int):
    from coach_lmu.sources.base import Compound
    i = [k for k, e in enumerate(events) if isinstance(e, TelemetrySample)][at]
    return [*events[:i], Compound(compound, compound), *events[i:]]


def test_every_lap_belongs_to_the_tyres_it_was_driven_on():
    events = SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * 6), compound="Wet")).events
    an = analyze(_fit(events, "Medium", 500), CFG)
    assert [k.key.compound for k in an.keys] == ["Medium"]
    assert len(an.keys[0].laps) == 7 and not any("incompleto" in r for l in an.keys[0].laps[:-1] for r in l.status.reasons)
    n = sum(isinstance(e, TelemetrySample) for e in events)
    an = analyze(_fit(events, "Medium", n // 2), CFG)                     # changed half-way
    assert [k.key.compound for k in an.keys] == ["Wet", "Medium"]


def test_the_compound_survives_the_recording(tmp_path):
    from coach_lmu.core.session_summary import summarize
    from coach_lmu.sources.base import Compound
    from coach_lmu.storage.recording import RecordingWriter, read_all
    events = _fit(SyntheticSource(SyntheticScenario(laps=("out", "flying"), compound="Wet")).events, "Medium", 500)
    with RecordingWriter(tmp_path / "a.clmu", {"app": "test"}) as w:
        for e in events:
            w.write(e)
    info, back = read_all(tmp_path / "a.clmu")
    assert not info.truncated and [e for e in back if isinstance(e, Compound)] == [Compound("Medium", "Medium")]
    assert summarize(back).sessions[0].front_compound == "Medium"         # what «Sessioni» shows
