"""The wider choice of problems, the alternatives and what the car's sensors add (ADR-0034)."""

import numpy as np
import pytest
from test_setup import svm

from coach_lmu.coaching import setup_advice as A
from coach_lmu.config import load_config
from coach_lmu.core.carsetup import NAMES, parse
from coach_lmu.core.setup import Facts, car_data
from coach_lmu.sources.base import CAR_FIELDS, WHEEL_FIELDS, CarState

CFG = load_config()["setup"]


def test_every_problem_has_answers_with_a_price_and_a_source():
    for b, _ in A.BEHAVIOURS:
        for ph in ([p for p, _ in A.PHASES] if A.needs_phase(b) else [""]):
            assert len(A._RULES[(b, ph)]) >= 3, (b, ph)
    assert {k for k, _ in A._RULES} == {b for b, _ in A.BEHAVIOURS}
    assert set(A._LOOSE) <= {b for b, _ in A.BEHAVIOURS}
    for (f, step), (how, why, risk, source) in A._MOVES.items():
        assert f in NAMES and step in (-1, 1) and how and why.endswith(".") and risk and not risk.endswith("."), f
        assert source in A.SOURCES
    used = {m for moves in A._RULES.values() for m in moves}
    assert used == set(A._MOVES)                                 # nothing written that can never be offered


def test_no_problem_is_answered_with_a_change_and_its_opposite():
    for key, moves in A._RULES.items():
        assert not {(f, -s) for f, s in moves} & set(moves), key


def test_alternatives_come_in_order_and_only_if_the_car_allows_them():
    s = parse(svm())
    found = A.suggestions(s, "under", "mid", set())
    assert len(found) >= 2 and found[0] == A.suggest(s, "under", "mid", set())
    assert all(c.risk and c.source in A.SOURCES and s.can_move(c.field, c.step) for c in found)
    assert found[0].id not in {c.id for c in A.suggestions(s, "under", "mid", {found[0].id})}


def test_dry_knowledge_is_only_a_rule_of_thumb_in_the_wet():
    s = parse(svm())
    assert {c.source for c in A.suggestions(s, "wet", "", set())} == {A.RULE}


def _state(t, **car):
    wheels = dict.fromkeys(WHEEL_FIELDS, 0.0) | {"surface_left": 350.0, "surface_center": 350.0, "surface_right": 350.0, "pressure": 160.0}
    rows = [wheels | {"wear": 1 - t * (2e-4 if w < 2 else 1e-4)} for w in range(4)]
    base = dict.fromkeys(CAR_FIELDS, 0.0) | {"front_ride_height": 0.03, "rear_ride_height": 0.04, "abs": 5, "tc": 5} | car
    return CarState(t, tuple(float(base[k]) for k in CAR_FIELDS), tuple(float(r[k]) for r in rows for k in WHEEL_FIELDS))


def _drive(**car):
    from dataclasses import replace

    from coach_lmu.sources.base import TelemetrySample
    zero = TelemetrySample(0, 0, 0, 0, 0, 0, 0, -30.0, 0, 0, 0, 0, 0, 0, 0, 0, 3, 5000, 0, False)
    for i in range(4000):                                        # 4 laps of 100 s
        t = i / 10
        braking = i % 10 < 4
        yield replace(zero, elapsed_time=t, lap_number=i // 1000, brake=0.8 * braking, throttle=0.0 if braking else 0.9)
        yield _state(t, abs_active=braking and i % 20 < 10, tc_active=not braking and i % 40 < 10, **car)


def test_the_sensors_of_the_car_are_summed_up():
    wheels, f = car_data(_drive(), CFG)
    assert len(wheels) == 4
    assert f.abs_share == pytest.approx(0.5, abs=0.02) and f.tc_share == pytest.approx(0.25, abs=0.02)
    assert f.wear[0] == pytest.approx(2 * f.wear[1], rel=0.05) and f.lowest == (pytest.approx(0.03), pytest.approx(0.04))
    assert f.temps[0] == pytest.approx(76.85, abs=0.1)


def test_a_car_without_abs_or_unpublished_heights_says_nothing():
    f = car_data(_drive(abs=0, front_ride_height=0.0, rear_ride_height=0.0), CFG)[1]
    assert f.abs_share is None and f.lowest is None and f.tc_share is not None
    assert car_data([], CFG) == ([], None)


def test_what_the_sensors_say_about_what_the_driver_feels():
    f = Facts(0.4, 0.1, (0.010, 0.007), (70.0, 65.0), (0.015, 0.02))
    said = {b: A.judgement(b, "", True, [], f, 0.1) for b, _ in A.BEHAVIOURS if not A.needs_phase(b)}
    assert "ABS" in said["lock_front"][0] and "40%" in said["lock_front"][0]
    assert "10%" in said["spin"][0] and "70 °C" in said["hot"][0] and "15 mm" in said["bottoms"][0]
    assert said["wear_front"][1] is True and said["wear_rear"][1] is False       # the laps say the opposite
    assert "1,00%" in said["wear_front"][0]
    assert all("mi fido" in A.judgement(b, "", True, [], None)[0] for b in said)
    even = A.judgement("wear_rear", "", True, [], Facts(wear=(0.0100, 0.0097)), 0.1)
    assert even[1] is True and "quasi uguali" in even[0]
