"""Where the time lost in a corner is born, not only where it shows (ADR-0021). Pure.

The window of a corner goes from the end of the straight before it to the end of the straight after it, so its
exit already includes that straight. It is split at the reference apex into entry and exit. Starting a stretch
slower than the reference costs time all along it, even when the driver then does everything right: that share is
charged to whoever caused the lower speed (the entry for the exit, the corner before for the entry). It is an
estimate, so it never exceeds the time really lost in the stretch. The three shares add up to the corner's loss.
"""

from __future__ import annotations

import enum
from dataclasses import dataclass

import numpy as np

from coach_lmu.core.corners import CornerDef
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.metrics import CornerMetrics

ORIGINS = ("previous", "entry", "exit")


class CauseKind(enum.Enum):
    MISTAKES = "mistakes"            # a few laps with a big mistake, the others are close to the reference
    PREVIOUS = "previous"            # already slower when leaving the corner before
    EARLY_BRAKE = "early_brake"
    EARLY_LIFT = "early_lift"        # off the throttle before the reference, at the end of the straight
    SOFT_BRAKE = "soft_brake"
    OVER_SLOW = "over_slow"          # same braking point, too slow at the apex
    ENTRY_OTHER = "entry_other"
    TOO_FAST_IN = "too_fast_in"      # brakes later or passes the apex faster, then waits for the throttle
    LATE_THROTTLE = "late_throttle"
    SLOW_THROTTLE = "slow_throttle"  # opens in time, full throttle late
    STRAIGHT = "straight"            # slower at full throttle: slipstream, fuel, not the driving
    EXIT_OTHER = "exit_other"


@dataclass(frozen=True)
class Cause:
    kind: CauseKind
    loss_s: float                    # mean seconds lost by this cause (without the laps with a big mistake)
    amount: float = 0.0              # what is wrong, in ``unit``: always positive
    unit: str = ""                   # "m" | "km/h" | "%" | "laps"
    apex_dv_kmh: float = 0.0         # speed at the reference apex, minus the reference
    laps: int = 0                    # laps looked at
    mistakes: int = 0                # laps left out for a big mistake
    rest_s: float = 0.0              # MISTAKES: mean seconds lost in the other laps
    shares: tuple[tuple[str, float], ...] = ()       # mean seconds by origin, in the laps without a big mistake
    seen: int = 0                    # of those laps, how many lose time where the cause is
    clean: int = 0

    @property
    def origin(self) -> str:
        k = CauseKind
        if self.kind in (k.MISTAKES, k.PREVIOUS):
            return self.kind.value
        return "entry" if self.kind in (k.EARLY_BRAKE, k.EARLY_LIFT, k.SOFT_BRAKE, k.OVER_SLOW, k.ENTRY_OTHER) else "exit"


def _at(ref: LapTrace, d: float) -> int:
    return int(np.clip(np.searchsorted(ref.d, d), 0, len(ref.d) - 1))


def _loss(lap: LapTrace, ref: LapTrace, a: int, b: int) -> float:
    return float((lap.t[b] - lap.t[a]) - (ref.t[b] - ref.t[a]))


def _inherited(lap: LapTrace, ref: LapTrace, a: int, b: int) -> float:
    """Part of the time lost in [a, b] due to the speed at ``a``: with the same acceleration the difference of
    v² stays constant. Drag shrinks it, so the actual loss is the limit."""
    lost = _loss(lap, ref, a, b)
    if b <= a:
        return 0.0
    r = np.maximum(ref.speed[a:b + 1], 1.0)
    v = np.sqrt(np.maximum(r ** 2 + float(lap.speed[a]) ** 2 - float(ref.speed[a]) ** 2, 25.0))
    diff = 1.0 / v - 1.0 / r
    model = float(np.sum((diff[1:] + diff[:-1]) / 2) * ref.step)
    return float(np.clip(model, min(0.0, lost), max(0.0, lost)))


def split(lap: LapTrace, m: CornerMetrics, ref: LapTrace, rm: CornerMetrics, c: CornerDef,
          throttle_min_diff: float) -> dict[str, float] | None:
    """Seconds lost by one lap in one corner, by origin."""
    if rm.apex is None or np.isnan(lap.speed).any() or np.isnan(lap.t).any():
        return None
    i0, i3 = _at(ref, c.seg_start), _at(ref, c.seg_end)
    i2 = min(max(_at(ref, rm.apex), i0), i3)
    # already braking or off the throttle where the window starts: slower by choice, not because of the corner before
    early = ((m.brake_point is not None and m.brake_point <= c.seg_start)
             or ref.throttle[i0] - lap.throttle[i0] >= throttle_min_diff)
    from_before = 0.0 if early else _inherited(lap, ref, i0, i2)
    from_apex = _inherited(lap, ref, i2, i3)
    entry, leaving = _loss(lap, ref, i0, i2), _loss(lap, ref, i2, i3)
    if i2 == i0:                                         # the slowest point is where the window starts
        return {"previous": from_apex, "entry": 0.0, "exit": leaving - from_apex}
    return {"previous": from_before, "entry": entry - from_before + from_apex, "exit": leaving - from_apex}


def _median(values) -> float | None:
    v = [x for x in values if x is not None]
    return float(np.median(v)) if v else None


def _later(ms: list[CornerMetrics], ref: CornerMetrics, name: str) -> float | None:
    r = getattr(ref, name)
    return None if r is None else _median([None if getattr(m, name) is None else getattr(m, name) - r for m in ms])


def _flat_out_loss(lap: LapTrace, m: CornerMetrics, ref: LapTrace, rm: CornerMetrics, c: CornerDef) -> float:
    """Seconds lost once both are at full throttle, beyond what the speed at that point explains."""
    if m.full_throttle is None or rm.full_throttle is None:
        return 0.0
    a, b = _at(ref, max(m.full_throttle, rm.full_throttle)), _at(ref, c.seg_end)
    return _loss(lap, ref, a, b) - _inherited(lap, ref, a, b) if a < b else 0.0


def _why(origin: str, lost: float, laps: list[LapTrace], ms: list[CornerMetrics], ref: LapTrace, rm: CornerMetrics,
         c: CornerDef, apex_dv: float, cfg: dict) -> tuple[CauseKind, float, str]:
    k = CauseKind
    brake = _later(ms, rm, "brake_point")
    if origin == "previous":
        i0 = _at(ref, c.seg_start)
        return k.PREVIOUS, max(0.0, float(np.median([(ref.speed[i0] - t.speed[i0]) * 3.6 for t in laps]))), "km/h"
    if origin == "entry":
        if brake is not None and brake <= -cfg["brake_min_diff_m"]:
            return k.EARLY_BRAKE, -brake, "m"
        i0 = _at(ref, c.seg_start)
        if np.median([ref.throttle[i0] - t.throttle[i0] for t in laps]) >= cfg["throttle_min_diff"]:
            return k.EARLY_LIFT, 0.0, ""
        peak = _later(ms, rm, "brake_peak")
        if peak is not None and peak <= -cfg["pressure_min_diff"]:
            return k.SOFT_BRAKE, -100 * peak, "%"
        if apex_dv <= -cfg["vmin_min_diff_kmh"]:
            return k.OVER_SLOW, -apex_dv, "km/h"
        return k.ENTRY_OTHER, 0.0, ""
    if np.mean([_flat_out_loss(t, m, ref, rm, c) for t, m in zip(laps, ms)]) >= cfg["main_share"] * lost:
        return k.STRAIGHT, 0.0, ""
    gas, full = _later(ms, rm, "throttle_on"), _later(ms, rm, "full_throttle")
    if gas is not None and gas >= cfg["throttle_min_diff_m"]:
        faster_in = apex_dv >= cfg["vmin_min_diff_kmh"] or (brake is not None and brake >= cfg["brake_min_diff_m"])
        return (k.TOO_FAST_IN if faster_in else k.LATE_THROTTLE), gas, "m"
    if full is not None and full >= cfg["throttle_min_diff_m"]:
        return k.SLOW_THROTTLE, full, "m"
    return k.EXIT_OTHER, 0.0, ""


def find(laps: list[LapTrace], metrics: list[list[CornerMetrics]], ref: LapTrace, ref_metrics: list[CornerMetrics],
         corners: list[CornerDef], cfg: dict) -> list[Cause | None]:
    """One cause per corner; None when no single one is clear.

    ``laps``: valid laps, without the reference. ``metrics``: per lap, per corner, in the same order.
    ``cfg``: the [causes] and [coaching] thresholds together.
    """
    out: list[Cause | None] = []
    for i, c in enumerate(corners):
        rm = ref_metrics[i]
        out.append(None)
        rows = [(t, m[i], s) for t, m in zip(laps, metrics) if (s := split(t, m[i], ref, rm, c, cfg["throttle_min_diff"])) is not None]
        if len(rows) < cfg["min_laps"]:
            continue
        total = np.array([sum(s.values()) for *_, s in rows])
        wrong = total > np.median(total) + cfg["mistake_s"]
        n_wrong = int(wrong.sum())
        clean = [r for r, w in zip(rows, wrong) if not w]
        mean_all, mean_clean = float(total.mean()), float(total[~wrong].mean())
        if n_wrong and mean_all >= cfg["min_loss_s"] and mean_clean < (1 - cfg["main_share"]) * mean_all:
            # kept only if the other laps do not have a clear cause of their own
            out[i] = Cause(CauseKind.MISTAKES, mean_all - mean_clean, n_wrong, "laps", 0.0, len(rows), n_wrong,
                           max(0.0, mean_clean))
        if len(clean) < cfg["min_laps"]:
            continue
        origins = {o: float(np.mean([s[o] for *_, s in clean])) for o in ORIGINS}
        worst = max(origins, key=origins.get)
        lost = origins[worst]
        repeats = float(np.mean([s[worst] > 0 for *_, s in clean]))
        if (mean_clean < cfg["min_loss_s"] or lost < cfg["min_loss_s"] or repeats < cfg["repeat_share"]
                or lost < cfg["main_share"] * sum(x for x in origins.values() if x > 0)):
            continue
        ts, ms = [t for t, *_ in clean], [m for _, m, _ in clean]
        ia = _at(ref, rm.apex)
        apex_dv = float(np.median([(t.speed[ia] - ref.speed[ia]) * 3.6 for t in ts]))
        kind, amount, unit = _why(worst, lost, ts, ms, ref, rm, c, apex_dv, cfg)
        out[i] = Cause(kind, lost, amount, unit, apex_dv, len(rows), n_wrong, 0.0, tuple(origins.items()),
                       sum(s[worst] > 0 for *_, s in clean), len(clean))
    return out
