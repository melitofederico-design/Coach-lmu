"""Understeer and slides measured on laps where the answer is known (ADR-0019)."""

from __future__ import annotations

import numpy as np
import pytest

from coach_lmu.coaching import setup_advice as A
from coach_lmu.config import load_defaults
from coach_lmu.core import balance as B
from coach_lmu.core.carsetup import parse
from coach_lmu.core.corners import CornerDef
from coach_lmu.core.laps import LapTrace
from coach_lmu.setup_history import effect
from test_setup import svm

CFG = load_defaults()["balance"]
A_, B_ = 12.0, 0.003
CENTRES = [300 + 500 * i for i in range(6)]                       # five slow corners and a fast one
CORNERS = [CornerDef(i + 1, f"Curva {i + 1}", c, c - 100, c + 100, 1) for i, c in enumerate(CENTRES)]


def lap(seed, mid=0.0, only=None, slide=None, esse=False):
    """``mid``: extra steering between brake and throttle, at the limit only; ``slide``: corner where the rear is caught on exit."""
    rng = np.random.default_rng(seed)
    d = np.arange(0.0, 3300.0)
    v, r = np.full(len(d), 60.0), np.zeros(len(d))
    brake, gas, extra, caught = np.zeros(len(d)), np.ones(len(d)), np.zeros(len(d)), np.zeros(len(d), bool)
    for n, c in enumerate(CENTRES, start=1):
        x = (d - c) / 100
        k = np.abs(x) < 1
        low = 50.0 if n == 6 else 28.0
        v[k] = low + (60 - low) * x[k] ** 2
        r[k] = np.cos(x[k] * np.pi / 2) * 15.0 / v[k] * (-1 if n % 2 else 1)
        if esse and n == 1:
            r[k & (x > 0.4)] *= -1.5
        brake[k & (x < -0.3)] = 0.6
        gas[k & (x < 0.2)] = 0.0
        if only is None or n in only:
            extra[k & (x >= -0.3) & (x < 0.2)] = mid
        if slide == n:
            caught |= k & (x > 0.25) & (x < 0.5)
    r += 0.02 * np.sin(d / 37)                                    # gentle bends: what the formula is fitted on
    extra[np.abs(v * r) < 9] = 0.0
    need = A_ * r / v + B_ * r * v
    steer = need * (1 + extra) + rng.normal(0, 0.002, len(d))
    steer[caught] = -0.5 * need[caught]
    z = np.zeros(len(d))
    t = np.r_[0, np.cumsum(1 / v[:-1])]
    return LapTrace(d, t, v, gas, brake, z, steer, z, z, d, z, z, r, float(t[-1]))


def seen(**kw):
    laps = [lap(s, **kw) for s in range(5)]
    model = B.fit(laps, CFG)
    return B.findings(B.measure(laps, CORNERS, model, CFG), CFG)


def test_the_formula_is_found_and_a_neutral_car_has_no_problems():
    m = B.fit([lap(s) for s in range(5)], CFG)
    assert (m.a, m.b) == (pytest.approx(A_, rel=0.03), pytest.approx(B_, rel=0.03)) and m.r2 > 0.9
    assert seen() == []


def test_understeer_everywhere_is_the_car_and_in_one_corner_is_not():
    f = seen(mid=0.6)[0]
    assert (f.behaviour, f.phase, f.of, f.general) == ("under", "mid", 5, True)
    assert f.amount == pytest.approx(0.6, abs=0.08)
    (one,) = seen(mid=0.6, only=[2])
    assert one.corners == ("Curva 2",) and not one.general


def test_a_caught_slide_is_seen_and_an_esse_is_not_a_slide():
    assert [(f.behaviour, f.phase, f.corners) for f in seen(slide=3)] == [("over", "exit", ("Curva 3",))]
    assert [f for f in seen(esse=True) if f.behaviour == "over"] == []


def test_laps_that_do_not_follow_the_formula_are_not_measured():
    noisy = [lap(s) for s in range(5)]
    for x in noisy:
        x.steering = np.random.default_rng(1).normal(0, 0.3, len(x.d))
    assert B.fit(noisy, CFG) is None and B.fit([], CFG) is None


def test_the_laps_decide_whether_to_touch_the_setup():
    car, local = seen(mid=0.6), seen(mid=0.6, only=[2])
    text, ok = A.judgement("under", "mid", True, car)
    assert ok and "Lo vedo anche" in text and "5 curve su 5" in text
    assert A.judgement("under", "mid", True, local)[1] is False
    assert A.judgement("over", "exit", True, car)[1] is False
    assert A.judgement("over", "exit", False, [])[1] is True             # not measurable: trust the driver
    assert A.judgement("lock_front", "", True, [])[1] is True


def test_a_change_that_feeds_another_general_problem_is_left_out():
    s = parse(svm())
    slides = B.Finding("over", "exit", ("Curva 1", "Curva 2", "Curva 3"), 5, 0.8, True)
    assert A.suggest(s, "under", "mid", set()).field == "SUSPENSION.FrontAntiSway"
    assert A.suggest(s, "under", "mid", set(), None, [slides]).field == "FRONT.Spring"       # leaves the exit alone
    few = B.Finding("over", "exit", ("Curva 1",), 5, 0.8, False)
    c = A.suggest(s, "under", "mid", set(), None, [few])
    assert c.field == "SUSPENSION.FrontAntiSway" and "curva 1" in c.caution
    assert set(A._EFFECT) <= set(A._MOVES)


def test_attaching_a_bar_comes_last_and_says_so():
    s, tried, order = parse(svm()), set(), []                     # the rear bar of this car is detached
    while (c := A.suggest(s, "under", "mid", tried)) is not None:
        order.append(c)
        tried.add(c.id)
    assert order[-1].field == "SUSPENSION.RearAntiSway" and "cambio grande" in order[-1].why
    assert all("cambio grande" not in c.why for c in order[:-1])


def test_the_effect_of_a_change_on_the_problem_itself():
    e = {p: (a, b) for p, a, b in effect([lap(s, mid=0.6) for s in range(4)], [lap(s, mid=0.3) for s in range(4, 8)], CORNERS, CFG)}
    assert e["mid"] == (pytest.approx(0.6, abs=0.08), pytest.approx(0.3, abs=0.08))
    assert abs(e["entry"][0] - e["entry"][1]) < 0.05
    assert "A centro curva: meno sottosterzo" in A.effect_text([("mid", 0.6, 0.3)], 0.1)
    assert effect([lap(0)], [lap(1)], CORNERS, CFG) == []


def test_against_the_session_of_the_best_lap():
    last, mild, same = ([lap(s + k, mid=m) for s in range(5)] for k, m in ((0, 0.7), (10, 0.4), (20, 0.68)))
    found = B.findings(B.measure(last, CORNERS, B.fit(last, CFG), CFG), CFG)
    f = B.compare(found, last, mild, CORNERS, CFG)[0]
    assert f.worse and (f.now, f.before) == (pytest.approx(0.7, abs=0.08), pytest.approx(0.4, abs=0.08))
    assert "è peggiorato" in A.finding_text(f) and "Può essere l'assetto" in A.finding_meaning(f)
    f = B.compare(found, last, same, CORNERS, CFG)[0]
    assert not f.worse and "quasi uguale" in A.finding_text(f) and "conta se lo senti" in A.finding_meaning(f)
    assert A.finding_title(f).startswith("Possibile")
    assert B.compare(found, last, mild[:1], CORNERS, CFG) == found        # too few laps to compare


def test_normal_extra_steering_does_not_forbid_the_cure_for_a_sliding_rear():
    s = parse(svm())
    names = ("Curva 1", "Curva 2", "Curva 3")
    calm = B.Finding("under", "exit", names, 5, 0.5, True)
    worse = B.Finding("under", "exit", names, 5, 0.5, True, 0.5, 0.2, True)
    assert "sottosterzo" in A.suggest(s, "over", "exit", set(), None, [calm]).caution
    offered = A.suggest(s, "over", "exit", set(), None, [worse])
    assert offered is None or not offered.caution
