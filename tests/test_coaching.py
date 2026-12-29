"""Phase 4: driver-coach rules, priorities, texts, reinforcement, live message windows."""

from __future__ import annotations

import re

import pytest

from coach_lmu.cli import main
from coach_lmu.coaching.kinds import AdviceKind as K
from coach_lmu.coaching.live_rules import can_deliver, message_windows, quiet_zones
from coach_lmu.coaching.rules import corner_advice, reinforcement
from coach_lmu.coaching.session_plan import coach
from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import CornerSummary, analyze
from coach_lmu.core.corners import CornerDef
from coach_lmu.core.metrics import CornerMetrics
from coach_lmu.core.reference import BrakingEstimate
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage.recording import RecordingWriter

CFG = load_defaults()
C = CFG["coaching"]
MAX_SHIFT = CFG["braking_margin"]["max_shift_m"]

REF = CornerMetrics(3, brake_point=300.0, brake_peak=0.9, vmin_kmh=100.0, apex=400.0, throttle_on=410.0,
                    full_throttle=440.0, entry_speed_kmh=250.0, mean_decel=20.0)


def _lap(**kw) -> CornerMetrics:
    base = dict(brake_point=300.0, brake_peak=0.9, vmin_kmh=100.0, apex=400.0, throttle_on=410.0,
                full_throttle=440.0)
    base.update(kw)
    return CornerMetrics(3, **base)


def _summary(loss=0.1, std=2.0, estimate=None) -> CornerSummary:
    corner = CornerDef(3, "Curva 3", 400.0, 380.0, 420.0, 1, 250.0, 500.0)
    return CornerSummary(corner, REF, 5, 300.0, std, 100.0, 1.0, 100.0, loss, loss, 9.0, 0.0, 0.8, estimate)


def _advice(recent, **kw):
    return corner_advice(_summary(**kw), recent, C, MAX_SHIFT)


# --------------------------------------------------------------------------- rules


def test_inconsistent_braking_gets_consistency_advice_not_brake_later():
    est = BrakingEstimate(3, 5.0, 9.0, 22.0, 20.0)
    a = _advice([_lap(brake_point=290.0)] * 3, std=12.0, estimate=est)
    assert a.kind is K.BRAKE_CONSISTENCY
    assert "costante" in a.text and "12" in a.text
    assert "più tardi" not in a.text


def test_brake_later_is_capped_at_five_metres():
    a = _advice([_lap(brake_point=288.0)] * 3)
    assert a.kind is K.BRAKE_LATER and a.amount == 5.0
    assert a.text == "Curva 3: stacca 5 m più tardi, come nel tuo giro migliore."
    assert not a.estimate


def test_brake_earlier_when_you_brake_later_than_your_best():
    a = _advice([_lap(brake_point=306.0)] * 3)
    assert a.kind is K.BRAKE_EARLIER and a.amount == 5.0 and "prima" in a.text


def test_braking_is_corrected_before_minimum_speed():
    a = _advice([_lap(brake_point=295.0, vmin_kmh=92.0)] * 3)
    assert a.kind is K.BRAKE_LATER


def test_then_pressure_then_vmin_then_throttle():
    assert _advice([_lap(brake_peak=0.75, vmin_kmh=92.0)] * 3).kind is K.BRAKE_PRESSURE
    a = _advice([_lap(vmin_kmh=92.0, throttle_on=430.0)] * 3)
    assert a.kind is K.VMIN and a.amount == C["max_vmin_step_kmh"] and a.target == pytest.approx(97.0)
    assert a.text == "Curva 3: tieni 5 km/h in più a centro curva (97 km/h)."
    a = _advice([_lap(throttle_on=416.0, full_throttle=470.0)] * 3)
    assert a.kind is K.THROTTLE_ON and a.amount == pytest.approx(6.0)
    assert _advice([_lap(full_throttle=452.0)] * 3).kind is K.FULL_THROTTLE


def test_no_loss_and_no_estimate_means_no_advice():
    assert _advice([_lap(brake_point=290.0)] * 3, loss=0.0) is None


def test_estimate_only_when_you_already_match_your_best():
    est = BrakingEstimate(3, 3.4, 3.4, 22.0, 20.0)
    a = _advice([_lap()] * 3, loss=0.0, estimate=est)
    assert a.kind is K.BRAKE_LATER and a.estimate
    assert "stima" in a.text and "3 m" in a.text
    # a real deviation from your best comes before the estimate
    assert not _advice([_lap(vmin_kmh=95.0)] * 3, estimate=est).estimate


def test_priority_is_time_lost_times_consistency():
    a = _advice([_lap(vmin_kmh=95.0)] * 3, loss=0.2, std=4.0)
    assert a.consistency == pytest.approx(1 / (1 + (4.0 / 8.0) ** 2))
    assert a.priority == pytest.approx(0.2 * a.consistency, abs=1e-4)


@pytest.mark.parametrize("recent", [
    [_lap(brake_point=290.0)], [_lap(brake_point=310.0)], [_lap(brake_peak=0.7)], [_lap(vmin_kmh=90.0)],
    [_lap(throttle_on=425.0)], [_lap(full_throttle=460.0)],
])
def test_every_advice_is_one_concrete_action_with_a_number(recent):
    a = _advice(recent * 3)
    assert a.text.startswith("Curva 3: ") and re.search(r"\d", a.text)
    assert len(a.short) <= 40 and re.search(r"\d", a.short)
    assert re.search(r"\d", a.exercise)


# --------------------------------------------------------------------------- reinforcement


def test_reinforcement_when_the_worked_point_improves():
    prev = {"corner": 3, "kind": "brake_later", "metric": "brake_point", "baseline": 295.0, "direction": 1}
    r = reinforcement(prev, [_lap(brake_point=299.0)] * 3, "Curva 3", C)
    assert r is not None and r.text == "Curva 3: bravo, ora stacchi 4 m più tardi della volta scorsa."
    assert reinforcement(prev, [_lap(brake_point=296.0)] * 3, "Curva 3", C) is None
    prev_v = {"corner": 3, "kind": "vmin", "metric": "vmin_kmh", "baseline": 95.0, "direction": 1}
    assert "3 km/h" in reinforcement(prev_v, [_lap(vmin_kmh=98.0)] * 3, "Curva 3", C).text
    prev_p = {"corner": 3, "kind": "brake_pressure", "metric": "brake_peak", "baseline": 0.80, "direction": 1}
    assert "+8 punti" in reinforcement(prev_p, [_lap(brake_peak=0.88)] * 3, "Curva 3", C).text
    prev_c = {"corner": 3, "kind": "brake_consistency", "metric": "brake_point_std", "baseline": 12.0,
              "direction": -1}
    steady = [_lap(brake_point=300.0), _lap(brake_point=302.0), _lap(brake_point=298.0)]
    assert "costante" in reinforcement(prev_c, steady, "Curva 3", C).text


# --------------------------------------------------------------------------- whole session


def _scenario(offsets, seed=397, laps=("out",) + ("flying",) * 5 + ("in",)):
    return SyntheticScenario(laps=laps, corner_offsets=tuple(offsets), seed=seed)


def _offsets(vmin_t4=-6.0, brake_t2=10.0, unsteady_t5=True):
    out = []
    for i, li in enumerate((2, 3, 4, 5)):
        out += [(li, 2, brake_t2, 0.0), (li, 4, 0.0, vmin_t4)]
        if unsteady_t5:
            out.append((li, 5, (-12.0, 14.0, -10.0, 16.0)[i], 0.0))
    return out


def test_session_coaching_on_synthetic_mistakes():
    ka = analyze(SyntheticSource(_scenario(_offsets())).events, CFG).keys[0]
    co = coach(ka, CFG)
    assert co.advice[4].kind is K.VMIN
    assert co.advice[2].kind is K.BRAKE_LATER and co.advice[2].amount == 5.0
    assert co.advice[5].kind is K.BRAKE_CONSISTENCY
    assert co.priorities[0].corner == 4                      # biggest loss x consistency
    assert len(co.priorities) == 3 and len(co.plan) == 3
    assert [p.corner for p in co.plan] == ka.top_corners[:3]
    assert all(p.exercise for p in co.plan)
    assert len({a.corner for a in co.advice.values()}) == len(co.advice)   # one advice per corner


def test_no_advice_below_three_valid_laps():
    ka = analyze(SyntheticSource(_scenario([], laps=("out", "flying", "flying", "in"))).events, CFG).keys[0]
    co = coach(ka, CFG)
    assert not co.enough_laps and not co.advice and "Servono almeno 3 giri validi" in co.note


def _record(path, scenario):
    with RecordingWriter(path, {"source": "synthetic"}) as w:
        for ev in SyntheticSource(scenario).iter_all():
            w.write(ev)


def test_next_session_praises_the_corrected_corner(tmp_path, capsys):
    _record(tmp_path / "s1.clmu", _scenario(_offsets()))
    _record(tmp_path / "s2.clmu", _scenario(_offsets(vmin_t4=0.0, unsteady_t5=False), seed=398))
    assert main(["analyze", str(tmp_path / "s1.clmu")]) == 0
    first = capsys.readouterr().out
    assert "Consigli prioritari" in first and "Piano per la prossima sessione" in first and "Esercizio" in first
    assert "★" not in first
    assert main(["analyze", str(tmp_path / "s2.clmu")]) == 0
    second = capsys.readouterr().out
    assert "★ Curva 4: ottimo, porti" in second
    assert "★ Curva 5: ottimo, la staccata è più costante" in second
    out = tmp_path / "r.html"
    assert main(["report", "2", "--out", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "Cosa è migliorato" in page and "consigli prioritari" in page and "Esercizio:" in page
    assert "Piano per la prossima sessione: le 3 curve dove perdi più tempo" in page


def test_report_is_still_deterministic_with_coaching(tmp_path):
    _record(tmp_path / "s1.clmu", _scenario(_offsets()))
    a, b = tmp_path / "a.html", tmp_path / "b.html"
    assert main(["report", str(tmp_path / "s1.clmu"), "--out", str(a)]) == 0
    assert main(["report", "1", "--out", str(b)]) == 0
    assert a.read_bytes() == b.read_bytes()


# --------------------------------------------------------------------------- live message windows


def test_long_messages_only_on_straights():
    ka = analyze(SyntheticSource(SyntheticScenario()).events, CFG).keys[0]
    ref_m = [s.ref for s in ka.corner_summaries]
    zones = quiet_zones(ref_m, C, CFG["metrics"]["exit_speed_distance_m"])
    L = float(ka.reference.d[-1])
    windows = message_windows(zones, L)
    for m in ref_m:                                         # never in braking or cornering
        for d in (m.brake_point, m.apex, (m.apex + m.full_throttle) / 2):
            assert not can_deliver(d, 1.0, windows, L)
        assert not can_deliver(m.brake_point - C["message_gap_before_brake_m"] + 1, 1.0, windows, L)
    t4, t5 = ref_m[3], ref_m[4]                             # the 1.4 km straight between T4 and T5
    start = t4.full_throttle + C["message_gap_after_exit_m"] + 1
    assert can_deliver(start, 500.0, windows, L)
    assert not can_deliver(start, t5.brake_point - start, windows, L)   # would run into the braking zone


def test_message_window_wraps_past_the_line():
    windows = message_windows([(200.0, 500.0), (900.0, 3500.0)], 3800.0)
    assert (3500.0, 4000.0) in windows
    assert can_deliver(3600.0, 300.0, windows, 3800.0)      # 3600 -> 3900 = 100 m into the next lap
    assert not can_deliver(3600.0, 500.0, windows, 3800.0)


def test_vmin_drill_without_braking_does_not_mention_the_brake():
    from coach_lmu.coaching.kinds import AdviceKind
    from coach_lmu.coaching.messages_it import exercise_text
    no_brake = exercise_text(AdviceKind.VMIN, "Curva 12", 5, 198, 193, braking=False)
    assert "freno" not in no_brake and "198 km/h" in no_brake
    assert "freno" in exercise_text(AdviceKind.VMIN, "Curva 3", 5, 120, 115)
