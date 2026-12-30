"""Where the time lost in a corner is born: known errors in, right phase out."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from coach_lmu.coaching.kinds import AdviceKind as K
from coach_lmu.coaching.messages_it import cause_text
from coach_lmu.coaching.rules import corner_advice
from coach_lmu.coaching.session_plan import coach
from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.core.causes import CauseKind as C, find, split
from coach_lmu.core.metrics import lap_metrics
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource

CFG = load_defaults()
THR = {**CFG["coaching"], **CFG["causes"]}


@pytest.fixture(scope="module")
def ka():
    off = tuple(x for lap in (2, 3, 4, 5) for x in ((lap, 2, 15.0, 0.0), (lap, 4, 0.0, -8.0)))
    sc = SyntheticScenario(laps=("out",) + ("flying",) * 5 + ("in",), corner_offsets=off, seed=397)
    return analyze(SyntheticSource(sc).events, CFG).keys[0]


def _driven(ref, speed, throttle=None, wait=0.0, at=0):
    """The reference lap at another speed; ``wait`` seconds more spent at one point."""
    d = 1 / speed - 1 / ref.speed
    t = ref.t + np.concatenate([[0.0], np.cumsum((d[1:] + d[:-1]) / 2) * ref.step])
    t[at + 1:] += wait
    return replace(ref, speed=speed, t=t, throttle=ref.throttle if throttle is None else throttle)


def _causes(ka, laps):
    m = lambda t: lap_metrics(t, ka.corners, CFG["metrics"], CFG["corners"]["smoothing_m"])
    return find(laps, [m(t) for t in laps], ka.reference, m(ka.reference), ka.corners, THR)


def _slower_from(ref, a, b, factor):
    v = ref.speed.copy()
    v[a:b] *= factor
    return v


def test_known_errors_on_entry(ka):
    by_no = {s.corner.number: s for s in ka.corner_summaries}
    assert by_no[2].cause.kind is C.EARLY_BRAKE and 12 < by_no[2].cause.amount < 18
    assert by_no[4].cause.kind is C.OVER_SLOW and 6 < by_no[4].cause.amount < 10
    co = coach(ka, CFG)
    assert co.advice[2].kind is K.BRAKE_LATER and co.advice[2].amount == 5.0
    assert co.advice[4].kind is K.VMIN


def test_a_slow_exit_is_blamed_on_the_corner_before(ka):
    ref, c = ka.reference, ka.corners[2]
    v = ref.speed.copy()
    v[int(ka.corners[1].apex_d):] *= 0.97                      # never recovered, throttle and brake as the reference
    assert split(_driven(ref, v), ka.corner_summaries[2].ref, ref, ka.corner_summaries[2].ref, c, 0.05)["previous"] > 0
    lifted = ref.throttle.copy()
    lifted[int(c.seg_start) - 10:int(c.apex_d)] = 0.0
    parts = split(_driven(ref, v, lifted), ka.corner_summaries[2].ref, ref, ka.corner_summaries[2].ref, c, 0.05)
    assert parts["previous"] == 0 and parts["entry"] > 0        # slower by choice


def test_the_shares_add_up_to_the_time_lost(ka):
    for lap in ka.valid_laps:
        for i, s in enumerate(ka.corner_summaries):
            parts = split(lap.trace, lap.metrics[i], ka.reference, s.ref, s.corner, 0.05)
            assert sum(parts.values()) == pytest.approx(lap.metrics[i].delta_ref, abs=0.02)


def test_same_speed_at_the_apex_but_late_on_the_throttle(ka):
    ref, i = ka.reference, 1
    rm, c = ka.corner_summaries[i].ref, ka.corners[i]
    on, end = int(rm.throttle_on), int(c.seg_end)
    gas = ref.throttle.copy()
    gas[on - 5:on + 12] = 0.0
    lap = _driven(ref, _slower_from(ref, on, end, 0.96), gas)
    cause = _causes(ka, [lap] * 3)[i]
    assert cause.kind is C.LATE_THROTTLE and cause.origin == "exit"
    s = replace(ka.corner_summaries[i], cause=cause, loss_vs_ref=cause.loss_s, brake_point_std=1.0)
    early = [replace(rm, brake_point=rm.brake_point - 8, throttle_on=rm.throttle_on + 12)]
    assert corner_advice(s, early, CFG["coaching"], 5.0).kind is K.THROTTLE_ON     # not "brake later"
    s = replace(s, cause=replace(cause, kind=C.TOO_FAST_IN, apex_dv_kmh=4.0))
    adv = corner_advice(s, [rm], CFG["coaching"], 5.0)
    assert adv.kind is K.BRAKE_EARLIER and adv.amount == CFG["coaching"]["brake_min_diff_m"]


def test_slower_at_full_throttle_is_not_the_driving(ka):
    ref, i = ka.reference, 1
    a, b = int(ka.corner_summaries[i].ref.full_throttle) + 15, int(ka.corners[i].seg_end)
    v = ref.speed.copy()
    v[a:b] *= np.linspace(1.0, 0.93, b - a)
    cause = _causes(ka, [_driven(ref, v)] * 3)[i]
    assert cause.kind is C.STRAIGHT
    s = replace(ka.corner_summaries[i], cause=cause, loss_vs_ref=cause.loss_s, brake_point_std=1.0)
    assert corner_advice(s, [s.ref], CFG["coaching"], 5.0) is None


def test_one_big_mistake_is_told_apart_from_the_usual_driving(ka):
    ref, i = ka.reference, 1
    spin = _driven(ref, ref.speed.copy(), wait=8.0, at=int(ka.corners[i].apex_d))
    cause = _causes(ka, [ref, ref, ref, spin])[i]
    assert cause.kind is C.MISTAKES and cause.mistakes == 1
    assert "un errore in 1 giro su 4" in cause_text(cause)
    slow = _driven(ref, _slower_from(ref, int(ka.corners[i].seg_start) + 20, int(ka.corners[i].apex_d) - 5, 0.9))
    spun = replace(slow, t=slow.t + 8.0 * (ref.d > ka.corners[i].apex_d))
    cause = _causes(ka, [slow, slow, slow, spun])[i]
    assert cause.kind is not C.MISTAKES and cause.mistakes == 1 and "non è contato" in cause_text(cause)


def test_too_slow_at_the_apex_never_gets_brake_earlier(ka):
    s = ka.corner_summaries[3]
    assert s.cause.kind is C.OVER_SLOW
    late = [replace(s.ref, brake_point=s.ref.brake_point + 9, vmin_kmh=s.ref.vmin_kmh - 6)]
    assert corner_advice(replace(s, brake_point_std=1.0), late, CFG["coaching"], 5.0).kind is K.VMIN


def test_few_laps_or_no_loss_give_no_cause(ka):
    assert _causes(ka, [ka.reference] * 5) == [None] * len(ka.corners)
    slow = _driven(ka.reference, ka.reference.speed * 0.9)
    assert _causes(ka, [slow] * 2) == [None] * len(ka.corners)
