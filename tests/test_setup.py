"""Setup trials (ADR-0017): one change at a time, judged by the lap times."""

from __future__ import annotations

import pytest

from coach_lmu.coaching import setup_advice as A
from coach_lmu.config import load_defaults
from coach_lmu.core.setup import tyres, verdict
from coach_lmu.sources.base import CAR_FIELDS, WHEEL_FIELDS, CarState, TelemetrySample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource

CFG = load_defaults()["setup"]


class Lap:
    def __init__(self, t, fuel=None):
        self.lap_time, self.meta = t, {"fuel": fuel}


def laps(*times, fuel=None):
    return [Lap(t, fuel) for t in times]


def test_verdict():
    base = laps(100.0, 100.1, 99.9, 100.0)
    assert verdict(base, laps(99.4, 99.5, 99.3), CFG).kind == "better"
    assert verdict(base, laps(100.6, 100.5, 100.7), CFG).kind == "worse"
    assert verdict(base, laps(99.9, 100.0, 100.1), CFG).kind == "unclear"
    assert verdict(base, laps(99.0, 101.0, 99.4), CFG).kind == "unclear"           # faster, but within the spread
    assert verdict(base, laps(99.0, 99.0), CFG).kind == "waiting"
    v = verdict(laps(100.0, 100.1, 99.9, fuel=0.8), laps(99.0, 99.1, 98.9, fuel=0.3), CFG)
    assert v.kind == "fuel" and "Non confrontabile" in A.verdict_text(v)
    assert A.verdict_text(verdict(base, laps(99.4, 99.5, 99.3), CFG)) == "Giro tipico 0,60 s più veloce. Tienila."


def test_every_symptom_has_changes_and_opposites_differ():
    for b, _ in A.BEHAVIOURS:
        for ph, _ in A.PHASES:
            opts = A.options(b, ph)
            assert opts and len({c.id for c in opts}) == len(opts)
            assert A.suggest(b, ph, {c.id for c in opts}) is None
            assert A.suggest(b, ph, {opts[0].id}) == opts[1]
    for ph, _ in A.PHASES:
        assert not {c.id for c in A.options("under", ph)} & {c.id for c in A.options("over", ph)}


def _with_states(events, temp_k=363.15, pressure=170.0):
    out, t0 = [], None
    for i, e in enumerate(events):
        out.append(e)
        if isinstance(e, TelemetrySample) and i % 10 == 0:
            t0 = e.elapsed_time if t0 is None else t0
            wheels = []
            for w in range(4):
                v = dict.fromkeys(WHEEL_FIELDS, 0.0)
                v.update(surface_left=temp_k - 5, surface_center=temp_k, surface_right=temp_k + 5, pressure=pressure,
                         wear=1.0 - 1e-4 * (e.elapsed_time - t0))
                wheels += v.values()
            out.append(CarState(e.elapsed_time, (0.0,) * len(CAR_FIELDS), tuple(wheels)))
    return out


def test_tyres_inside_outside_and_plausibility():
    ev = SyntheticSource(SyntheticScenario()).events
    fl, fr, *_ = tyres(_with_states(ev), CFG)
    assert (fl.inside, fl.middle, fl.outside) == pytest.approx((95.0, 90.0, 85.0))
    assert (fr.inside, fr.outside) == pytest.approx((85.0, 95.0))
    assert fl.pressure == 170.0 and fl.wear_per_lap == pytest.approx(0.0065, rel=0.05)
    odd = tyres(_with_states(ev, temp_k=90.0, pressure=2.0), CFG)[0]             # not kelvin, not kPa: not shown
    assert odd.middle is None and odd.pressure is None
    assert tyres(ev, CFG) == []


def test_a_reverted_change_is_not_the_base_of_the_next():
    from coach_lmu.ui.setup_page import judge
    row = lambda i, after, c: {"id": i, "after_session": after, "change_id": c}
    good, bad, best = laps(100.0, 100.1, 99.9), laps(101.0, 101.1, 100.9), laps(99.0, 99.1, 98.9)
    sessions = [(1, "", good), (2, "", bad), (3, "", best)]
    rows = [row(1, 1, "tc_up"), row(2, 2, A.REVERT), row(3, 2, "arb_rear_soft")]
    a, b = judge(rows, sessions, CFG)
    assert (a.verdict.kind, a.reverted) == ("worse", True)
    assert b.verdict.kind == "better" and b.verdict.change_s == pytest.approx(-1.0)     # against 100.0, not 101.0
    # kept instead: the next change starts from the slower setup
    assert judge([rows[0], row(3, 2, "arb_rear_soft")], sessions, CFG)[1].verdict.change_s == pytest.approx(-2.0)
    assert judge([row(1, 0, "tc_up")], sessions, CFG)[0].verdict.kind == "no_base"
