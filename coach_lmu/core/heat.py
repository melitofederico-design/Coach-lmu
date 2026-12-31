"""Balance of the tyre temperatures and what a setup change did to them (ADR-0037). Pure.

A stint is a tuple of laps, each the mean carcass temperature of FL, FR, RL, RR in Celsius.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

Stint = tuple[tuple[float, ...], ...]


@dataclass(frozen=True)
class HeatBalance:
    front: float                 # last lap of the stint, mean of the two wheels
    rear: float
    left_front: float            # left minus right
    left_rear: float
    wheel: int                   # the hottest
    settles_at: float | None     # estimate of where that one stops rising; None: too few laps, or no curve fits


def balance(stint: Stint, cfg: dict) -> HeatBalance | None:
    if len(stint) < cfg["heat_min_laps"]:
        return None
    fl, fr, rl, rr = stint[-1]
    wheel = int(np.argmax(stint[-1]))
    return HeatBalance((fl + fr) / 2, (rl + rr) / 2, fl - fr, rl - rr, wheel, settles([lap[wheel] for lap in stint], cfg))


def settles(temps: list[float], cfg: dict) -> float | None:
    """The level a first-order warm-up tends to. The out lap is left out: it is not driven at pace."""
    y = np.array(temps[1:])
    if len(temps) < cfg["heat_estimate_laps"]:
        return None
    n, best = np.arange(len(y)), None
    for tau in np.arange(1.0, cfg["heat_max_tau_laps"], 0.1):
        a = np.column_stack([np.ones(len(y)), np.exp(-n / tau)])
        c, *_ = np.linalg.lstsq(a, y, rcond=None)
        err = float(np.sqrt(np.mean((a @ c - y) ** 2)))
        if best is None or err < best[0]:
            best = err, float(c[0]), tau
    err, level, tau = best
    # still climbing almost straight: the data say nothing on where it ends
    if err > cfg["heat_fit_error_c"] or level < y[-1] or tau > len(y):
        return None
    return level


def change(before: Stint, after: Stint, cfg: dict) -> tuple[float, ...] | None:
    """Mean difference per wheel, lap by lap of the stint; None if the stints cannot be compared."""
    if not before or not after or abs(sum(after[0]) - sum(before[0])) / 4 > cfg["heat_start_c"]:
        return None                                      # they did not start from the same tyre temperature
    pairs = list(zip(before, after))[cfg["heat_skip_laps"]:]
    if len(pairs) < cfg["min_laps"]:
        return None
    return tuple(float(np.mean([b[w] - a[w] for a, b in pairs])) for w in range(4))
