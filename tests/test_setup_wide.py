"""The wider choice of problems, the alternatives and what the car's sensors add (ADR-0034)."""

import numpy as np
import pytest
from test_setup import svm

from coach_lmu.coaching import setup_advice as A
from coach_lmu.config import load_config
from coach_lmu.core.carsetup import NAMES, parse
from coach_lmu.core.setup import Facts, car_data, carcass_window, longest_stint, own_window, OwnWindow
from coach_lmu.sources.base import CAR_FIELDS, WHEEL_FIELDS, CarState

CFG = load_config()["setup"]


def test_every_problem_has_answers_with_a_price_and_a_source():
    for b, _ in A.BEHAVIOURS:
        for ph in ([p for p, _ in A.PHASES] if A.needs_phase(b) else [""]):
            assert len(A._RULES[(b, ph)]) >= 2, (b, ph)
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


def test_wet_advice_names_the_wet_source():
    s = parse(svm())
    found = A.suggestions(s, "wet", "", set())
    assert {c.source for c in found} <= {A.WET, A.RULE} and any(c.source == A.WET for c in found)


def test_a_source_about_other_classes_says_so():
    warns = lambda source, car: "Non parla della categoria" in A.source_text(source, car)
    assert not warns(A.LMU, "LMP3 Ligier") and warns(A.LMU, "GT3 Ford Mustang LMGT3")
    assert not warns(A.GUIDE, "GT3 Ford Mustang LMGT3") and warns(A.GUIDE, "LMP2 Oreca 07")
    assert not any(warns(s, "LMP2 Oreca 07") for s in (A.GAME, A.FORUM, A.RULE))


def test_settings_whose_direction_is_disputed_are_never_offered():
    fields = {f for f, _ in A._MOVES}
    assert not fields & {"CONTROLS.TCSlipAngleMap", "REAR.SlowRebound", "FRONT.SlowRebound", "FRONT.Camber", "REAR.Camber"}


def test_the_drivers_own_window_comes_from_the_fastest_laps():
    times = {5: 85.62, 6: 85.54, 7: 87.38, 8: 86.36, 10: 85.92, 99: 80.0}      # lap 99 has no temperatures
    by_lap = dict(enumerate(REAL, 1))
    own = own_window(times, by_lap, CFG)
    assert own.laps == 3 and own.wheels[0] == (73.6, 89.1) and own.wheels[1] == (62.3, 76.9)
    assert own_window({5: 85.62, 6: 85.54}, by_lap, CFG) is None and own_window({}, by_lap, CFG) is None
    text = A.own_text(own)
    assert "Nei tuoi 3 giri più veloci" in text and "anteriore sinistra 74-89 °C" in text
    assert "62 °C," in A.own_text(OwnWindow(3, ((62.0, 62.2),) * 4))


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


def test_a_car_without_abs_or_unpublished_heights_says_nothing():
    f = car_data(_drive(abs=0, front_ride_height=0.0, rear_ride_height=0.0), CFG)[1]
    assert f.abs_share is None and f.lowest is None and f.tc_share is not None
    assert car_data([], CFG) == ([], None)


# the driver's stint at Indianapolis on 30/12/2026, Mustang GT3, lap means
REAL = ((30.3, 28.5, 31.4, 30.4), (48.7, 42.2, 49.1, 45.0), (59.7, 50.2, 59.5, 53.2), (67.5, 57.0, 66.4, 59.5),
        (73.6, 62.3, 71.6, 64.3), (79.4, 67.8, 75.9, 68.5), (83.8, 71.9, 79.6, 71.7), (86.5, 74.3, 81.6, 73.7),
        (87.8, 75.7, 82.1, 74.5), (89.1, 76.9, 83.0, 75.2))


def test_the_longest_stint_starts_again_with_cold_tyres():
    earlier = REAL[:4]
    laps = list(enumerate((*earlier, *REAL), 32))
    assert longest_stint(laps, CFG["new_tyres_drop_c"]) == REAL
    assert longest_stint([], 10.0) == () and longest_stint([(3, REAL[0])], 10.0) == REAL[:1]
    assert longest_stint([(1, REAL[4]), (2, REAL[5]), (9, REAL[6])], 10.0) == REAL[4:6]      # laps missing in between


def test_the_window_follows_the_class():
    w = lambda car: carcass_window(car, CFG)
    assert w("GT3 Ford Mustang LMGT3") == (70, 90) and w("LMP2 Oreca 07") == (75, 90) and w("Hypercar") == (80, 90)
    assert w("GTE") == (75, 90) and w("LMP3 Ligier") is None and w(" ") is None


def test_hot_and_cold_are_read_from_the_carcass():
    gt3 = (70.0, 90.0)
    hot = A.carcass_text("hot", REAL, gt3)
    assert "l'anteriore sinistra: carcassa a 89 °C, dentro la finestra indicativa di 70-90 °C, e saliva ancora di 1,3 °C a giro." in hot
    assert "al giro 7 dello stint" in A.carcass_text("cold", REAL, gt3)
    assert "non sono arrivate tutte" in A.carcass_text("cold", REAL[:5], gt3) and "l'anteriore destra ha finito a 62 °C" in A.carcass_text("cold", REAL[:5], gt3)
    assert "sopra la finestra" in A.carcass_text("hot", REAL, (70.0, 85.0)) and "sotto la finestra" in A.carcass_text("hot", REAL[:3], gt3)
    just = (*REAL, (90.1, 79.0, 84.0, 77.9))
    assert "a 90 °C, dentro la finestra" in A.carcass_text("hot", just, gt3)
    for b in ("hot", "cold", ""):
        assert "non ho una temperatura" in A.carcass_text(b, REAL, None)
        assert A.carcass_text(b, REAL[:1], gt3)


def test_what_the_sensors_say_about_what_the_driver_feels():
    f = Facts(0.4, 0.1, (0.010, 0.007), REAL, (0.015, 0.02))
    said = {b: A.judgement(b, "", True, [], f, 0.1) for b, _ in A.BEHAVIOURS if not A.needs_phase(b)}
    assert "ABS" in said["lock_front"][0] and "40%" in said["lock_front"][0]
    assert "10%" in said["spin"][0] and "89 °C" in said["hot"][0] and "15 mm" in said["bottoms"][0]
    assert said["wear_front"][1] is True and said["wear_rear"][1] is False       # the laps say the opposite
    assert "1,00%" in said["wear_front"][0]
    assert all("mi fido" in A.judgement(b, "", True, [], None)[0] for b in said)
    even = A.judgement("wear_rear", "", True, [], Facts(wear=(0.0100, 0.0097)), 0.1)
    assert even[1] is True and "quasi uguali" in even[0]
