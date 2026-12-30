"""Driver-coach rules (brief §4). Pure: inputs are the Phase 3 analysis results.

One advice per corner, one change at a time, always with a number:
1. inconsistent braking (σ > ``inconsistent_brake_std_m``) -> consistency, never "brake later";
2. braking point vs your reference, 3. brake pressure, 4. minimum speed,
5. throttle pick-up, 6. full throttle;
7. only if you already match your best: the braking-margin estimate ("stima").
When the cause of the loss is known (core/causes.py), the advice is only about the phase where it is born:
no braking advice for time lost with the throttle, and none at all when it is not lost in this corner.
Priority = mean time lost in the corner x consistency factor.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from coach_lmu.coaching import messages_it as M
from coach_lmu.coaching.kinds import AdviceKind as K
from coach_lmu.core.analysis import CornerSummary
from coach_lmu.core.causes import CauseKind
from coach_lmu.core.metrics import CornerMetrics


@dataclass
class Advice:
    corner: int
    name: str
    kind: K
    amount: float              # size of the change (m, km/h or 0..1)
    target: float | None
    current: float | None
    estimate: bool             # based on the braking-margin estimate
    text: str
    short: str
    exercise: str
    loss_s: float              # mean time lost vs reference in this corner
    consistency: float         # 0..1
    priority: float
    confidence: float
    metric: str                # what is measured next time (reinforcement)
    baseline: float
    direction: int             # +1: the metric should grow, -1: shrink


def consistency_factor(brake_std: float | None, cfg: dict) -> float:
    if brake_std is None:
        return 1.0
    return 1.0 / (1.0 + (brake_std / cfg["inconsistent_brake_std_m"]) ** 2)


def _mean(values) -> float | None:
    vals = [v for v in values if v is not None]
    return float(np.mean(vals)) if vals else None


def metric_value(metric: str, recent: list[CornerMetrics]) -> float | None:
    if metric == "brake_point_std":
        vals = [m.brake_point for m in recent if m.brake_point is not None]
        return float(np.std(vals, ddof=1)) if len(vals) >= 2 else None
    return _mean(getattr(m, metric) for m in recent)


def corner_advice(s: CornerSummary, recent: list[CornerMetrics], cfg: dict, max_shift_m: float) -> Advice | None:
    """``cfg`` is the ``[coaching]`` section; ``recent`` the last valid laps of the session."""
    ref = s.ref
    loss = s.loss_vs_ref if s.loss_vs_ref is not None else 0.0
    losing = loss >= cfg["min_loss_s"]
    std = s.brake_point_std
    cons = consistency_factor(std, cfg)
    name = s.corner.name

    def make(kind: K, amount: float, target, current, metric: str, baseline: float, direction: int,
             estimate: bool = False) -> Advice:
        text, short = M.advice_texts(kind, name, amount, target, current, estimate)
        if s.rival and not estimate:
            text = M.rival_text(text, kind, getattr(ref, metric, None), current)
        return Advice(s.corner.number, name, kind, amount, target, current, estimate, text, short,
                      M.exercise_text(kind, name, amount, target, current, estimate,
                                      braking=ref.brake_point is not None), loss, cons,
                      round(max(loss, 0.0) * cons, 4), s.confidence, metric, baseline, direction)

    if not losing and s.estimate is None:
        return None
    if std is not None and std > cfg["inconsistent_brake_std_m"] and ref.brake_point is not None:
        return make(K.BRAKE_CONSISTENCY, std, cfg["inconsistent_brake_std_m"], std, "brake_point_std", std, -1)
    cause = s.cause if losing else None
    if cause is not None and cause.kind in (CauseKind.MISTAKES, CauseKind.PREVIOUS, CauseKind.STRAIGHT):
        return None
    entry, leaving = cause is None or cause.origin == "entry", cause is None or cause.origin == "exit"
    if cause is not None and cause.kind is CauseKind.TOO_FAST_IN:
        bp = metric_value("brake_point", recent)
        if ref.brake_point is not None and bp is not None:
            amount = min(max(bp - ref.brake_point, cfg["brake_min_diff_m"]), max_shift_m)
            return make(K.BRAKE_EARLIER, amount, bp - amount, bp, "brake_point", bp, -1)
    if losing and entry and (cause is None or cause.kind not in (CauseKind.OVER_SLOW, CauseKind.EARLY_LIFT)):
        bp = metric_value("brake_point", recent)
        if ref.brake_point is not None and bp is not None:
            diff = ref.brake_point - bp
            if diff >= cfg["brake_min_diff_m"]:
                amount = min(diff, max_shift_m)
                return make(K.BRAKE_LATER, amount, bp + amount, bp, "brake_point", bp, +1)
            if diff <= -cfg["brake_min_diff_m"] and cause is None:
                amount = min(-diff, max_shift_m)
                return make(K.BRAKE_EARLIER, amount, bp - amount, bp, "brake_point", bp, -1)
        peak = metric_value("brake_peak", recent)
        if ref.brake_peak is not None and peak is not None and ref.brake_peak - peak >= cfg["pressure_min_diff"]:
            return make(K.BRAKE_PRESSURE, ref.brake_peak - peak, ref.brake_peak, peak, "brake_peak", peak, +1)
    if losing and entry:
        vmin = metric_value("vmin_kmh", recent)
        if ref.vmin_kmh is not None and vmin is not None and ref.vmin_kmh - vmin >= cfg["vmin_min_diff_kmh"]:
            amount = min(ref.vmin_kmh - vmin, cfg["max_vmin_step_kmh"])
            return make(K.VMIN, amount, vmin + amount, vmin, "vmin_kmh", vmin, +1)
    if losing and leaving:
        for kind, metric in ((K.THROTTLE_ON, "throttle_on"), (K.FULL_THROTTLE, "full_throttle")):
            cur = metric_value(metric, recent)
            ref_v = getattr(ref, metric)
            if ref_v is not None and cur is not None and cur - ref_v >= cfg["throttle_min_diff_m"]:
                amount = min(cur - ref_v, cfg["max_throttle_step_m"])
                return make(kind, amount, cur - amount, cur, metric, cur, -1)
    if s.estimate is not None and entry:
        bp = metric_value("brake_point", recent)
        if bp is not None:
            return make(K.BRAKE_LATER, s.estimate.shift_m, bp + s.estimate.shift_m, bp, "brake_point", bp, +1,
                        estimate=True)
    return None


# --------------------------------------------------------------------------- reinforcement


@dataclass
class Reinforcement:
    corner: int
    name: str
    kind: K
    improvement: float
    text: str


def reinforcement(previous: dict, recent: list[CornerMetrics], name: str, cfg: dict) -> Reinforcement | None:
    """``previous``: an advice given in an earlier session (kind, metric, baseline, direction)."""
    kind = K(previous["kind"])
    cur = metric_value(previous["metric"], recent)
    if cur is None:
        return None
    gained = (cur - previous["baseline"]) * previous["direction"]
    if kind.unit == "km/h":
        threshold, shown = cfg["reinforcement_min_improvement_kmh"], gained
    elif kind.unit == "%":
        threshold, shown = cfg["reinforcement_min_improvement_pressure"], gained * 100
    else:
        threshold, shown = cfg["reinforcement_min_improvement_m"], gained
    if gained < threshold:
        return None
    return Reinforcement(previous["corner"], name, kind, shown, M.reinforcement_text(kind, name, shown))
