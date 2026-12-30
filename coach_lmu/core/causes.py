"""Where the time lost in a corner is born, not only where it shows (ADR-0021). Pure.

The window of a corner is split into the approach (up to the braking point), the entry (to the apex) and the exit.
A lower speed at the start of an approach or of an exit costs time all the way, even when the driver then does
everything like the reference: with the same acceleration the difference of v² stays constant. That share is
charged to the phase that caused the lower speed, the rest to the phase itself. The four shares add up to the
time lost in the corner.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, replace

import numpy as np

from coach_lmu.core.corners import CornerDef
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.metrics import CornerMetrics

ORIGINS = ("previous", "approach", "entry", "exit")


class CauseKind(enum.Enum):
    PREVIOUS = "previous"            # already slower when leaving the corner before
    LIFT = "lift"                    # off the throttle before braking
    STRAIGHT = "straight"            # slower on the straight at the same throttle
    EARLY_BRAKE = "early_brake"
    SOFT_BRAKE = "soft_brake"
    OVER_SLOW = "over_slow"          # same braking point, too slow at the apex
    ENTRY_OTHER = "entry_other"
    TOO_FAST_IN = "too_fast_in"      # gains on entry, pays more on exit
    LATE_THROTTLE = "late_throttle"
    SLOW_THROTTLE = "slow_throttle"  # opens in time, full throttle late
    EXIT_OTHER = "exit_other"


@dataclass(frozen=True)
class Cause:
    kind: CauseKind
    origins: dict[str, float]        # mean seconds lost, by where they are born; they add up to the corner's loss
    amount: float                    # what is wrong, in ``unit``: always positive
    unit: str                        # "m" | "km/h" | "%" | ""
    apex_dv_kmh: float               # speed at the reference apex, minus the reference
    throttle_later_m: float | None
    brake_later_m: float | None
    share_of_laps: float             # laps in which this origin costs time
    downstream: float = 0.0          # further seconds lost before the next corner because of this exit


def _cumulative_loss(speed: np.ndarray, ref: np.ndarray, step: float) -> float:
    d = 1.0 / np.maximum(speed, 1.0) - 1.0 / np.maximum(ref, 1.0)
    return float(np.sum((d[1:] + d[:-1]) / 2) * step) if len(d) > 1 else 0.0


def _inherited(ref: np.ndarray, start_speed: float, step: float) -> float:
    """Time lost over a stretch by starting at ``start_speed`` and then accelerating like the reference."""
    offset = start_speed ** 2 - float(ref[0]) ** 2
    return _cumulative_loss(np.sqrt(np.maximum(ref ** 2 + offset, 25.0)), ref, step)


def split(lap: LapTrace, m: CornerMetrics, ref: LapTrace, rm: CornerMetrics, c: CornerDef) -> dict[str, float] | None:
    """Seconds lost by one lap in one corner, by origin."""
    if rm.apex is None or m.apex is None or np.isnan(lap.speed).any():
        return None
    brakes = [x.brake_point if x.brake_point is not None else x.turn_in for x in (m, rm)]
    i0, i2, i3 = (int(np.clip(np.searchsorted(ref.d, d), 0, len(ref.d) - 1)) for d in (c.seg_start, rm.apex, c.seg_end))
    first = min((b for b in brakes if b is not None), default=rm.apex)
    i1 = int(np.clip(np.searchsorted(ref.d, first), i0, i2))
    if not i0 < i2 < i3:
        return None
    v, r, step = lap.speed, ref.speed, ref.step
    approach = _cumulative_loss(v[i0:i1 + 1], r[i0:i1 + 1], step)
    entry = _cumulative_loss(v[i1:i2 + 1], r[i1:i2 + 1], step)
    leaving = _cumulative_loss(v[i2:i3 + 1], r[i2:i3 + 1], step)
    from_before = _inherited(r[i0:i1 + 1], float(v[i0]), step)
    from_apex = _inherited(r[i2:i3 + 1], float(v[i2]), step)
    return {"previous": from_before, "approach": approach - from_before, "entry": entry + from_apex,
            "exit": leaving - from_apex}


def _median(values) -> float | None:
    v = [x for x in values if x is not None]
    return float(np.median(v)) if v else None


def _later(metrics: list[CornerMetrics], ref: CornerMetrics, name: str) -> float | None:
    r = getattr(ref, name)
    return None if r is None else _median([None if getattr(m, name) is None else getattr(m, name) - r for m in metrics])


def _why(origin: str, laps: list[LapTrace], ms: list[CornerMetrics], ref: LapTrace, rm: CornerMetrics, c: CornerDef,
         apex_dv: float, cfg: dict) -> tuple[CauseKind, float, str]:
    k = CauseKind
    brake, gas, full = (_later(ms, rm, n) for n in ("brake_point", "throttle_on", "full_throttle"))
    i0 = int(np.searchsorted(ref.d, c.seg_start))
    if origin == "previous":
        return k.PREVIOUS, max(0.0, float(np.median([(ref.speed[i0] - t.speed[i0]) * 3.6 for t in laps]))), "km/h"
    if origin == "approach":
        end = min(x for x in (rm.brake_point, rm.turn_in, rm.apex) if x is not None) + min(0.0, brake or 0.0)
        i1 = max(i0 + 1, int(np.searchsorted(ref.d, end)))
        less = float(np.median([np.mean(ref.throttle[i0:i1] - t.throttle[i0:i1]) for t in laps]))
        return (k.LIFT, 100 * less, "%") if less >= cfg["throttle_share_min_diff"] else (k.STRAIGHT, 0.0, "")
    if origin == "entry":
        if brake is not None and brake <= -cfg["brake_min_diff_m"]:
            return k.EARLY_BRAKE, -brake, "m"
        peak = _later(ms, rm, "brake_peak")
        if peak is not None and peak <= -cfg["pressure_min_diff"]:
            return k.SOFT_BRAKE, -100 * peak, "%"
        if apex_dv <= -cfg["vmin_min_diff_kmh"]:
            return k.OVER_SLOW, -apex_dv, "km/h"
        return k.ENTRY_OTHER, 0.0, ""
    if gas is not None and gas >= cfg["throttle_min_diff_m"]:
        faster_in = apex_dv >= cfg["vmin_min_diff_kmh"] or (brake is not None and brake >= cfg["brake_min_diff_m"])
        return (k.TOO_FAST_IN if faster_in else k.LATE_THROTTLE), gas, "m"
    if full is not None and full >= cfg["throttle_min_diff_m"]:
        return k.SLOW_THROTTLE, full, "m"
    return k.EXIT_OTHER, 0.0, ""


def find(laps: list[LapTrace], metrics: list[list[CornerMetrics]], ref: LapTrace, ref_metrics: list[CornerMetrics],
         corners: list[CornerDef], cfg: dict) -> list[Cause | None]:
    """One cause per corner; None without a clear one. ``cfg``: the [causes] and [coaching] thresholds together.

    ``metrics``: per lap, per corner, in the order of ``laps``.
    """
    out: list[Cause | None] = []
    before: list[float] = []                             # per corner: mean loss inherited from the corner before
    for i, c in enumerate(corners):
        rm = ref_metrics[i]
        rows = [(t, m[i], s) for t, m in zip(laps, metrics) if (s := split(t, m[i], ref, rm, c)) is not None]
        before.append(float(np.mean([s["previous"] for *_, s in rows])) if rows else 0.0)
        out.append(None)
        if len(rows) < cfg["min_laps"]:
            continue
        origins = {o: float(np.mean([s[o] for *_, s in rows])) for o in ORIGINS}
        worst = max(origins, key=origins.get)
        share = float(np.mean([s[worst] > 0 for *_, s in rows]))
        positive = sum(x for x in origins.values() if x > 0)
        if (sum(origins.values()) < cfg["min_loss_s"] or origins[worst] < cfg["min_loss_s"]
                or origins[worst] < cfg["main_share"] * positive or share < cfg["repeat_share"]):
            continue
        ts, ms = [t for t, *_ in rows], [m for _, m, _ in rows]
        ia = int(np.clip(np.searchsorted(ref.d, rm.apex), 0, len(ref.d) - 1))
        apex_dv = float(np.median([(t.speed[ia] - ref.speed[ia]) * 3.6 for t in ts]))
        kind, amount, unit = _why(worst, ts, ms, ref, rm, c, apex_dv, cfg)
        out[i] = Cause(kind, origins, amount, unit, apex_dv, _later(ms, rm, "throttle_on"), _later(ms, rm, "brake_point"), share)
    for i, cause in enumerate(out[:-1]):                 # the last corner pays on the next lap: not measured
        if cause is not None and cause.kind is not CauseKind.PREVIOUS and before[i + 1] >= cfg["min_loss_s"]:
            out[i] = replace(cause, downstream=before[i + 1])
    return out
