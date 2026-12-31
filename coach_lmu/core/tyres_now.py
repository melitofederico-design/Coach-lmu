"""The four tyres at this moment, against the optimal temperature LMU publishes (ADR-0038). Pure."""

from __future__ import annotations

from dataclasses import dataclass

from coach_lmu.sources.base import WHEEL_FIELDS, CarState

_CARCASS, _OPTIMAL, _WEAR = (WHEEL_FIELDS.index(n) for n in ("carcass", "optimal", "wear"))
KELVIN = 273.15


@dataclass(frozen=True)
class TyreNow:
    temp_c: int
    optimal_c: int | None            # None: LMU publishes nothing credible, so there is no judgement
    level: int                       # -1 cold, 0 fine, +1 hot
    left: int                        # % of tread left


def tyres_now(car: CarState, cfg: dict) -> tuple[TyreNow, ...] | None:
    """Front left, front right, rear left, rear right. None: the game sends no tyre data."""
    n, (lo, hi), band = len(WHEEL_FIELDS), cfg["optimal_range_c"], cfg["optimal_band_c"]
    out = []
    for i in range(4):
        w = car.wheels[i * n:(i + 1) * n]
        if len(w) < n or not w[_CARCASS] > 0:
            return None
        temp, best = w[_CARCASS] - KELVIN, w[_OPTIMAL]
        known = lo <= best <= hi
        level = 0 if not known or abs(temp - best) <= band else (1 if temp > best else -1)
        out.append(TyreNow(round(temp), round(best) if known else None, level, round(w[_WEAR] * 100)))
    return tuple(out)
