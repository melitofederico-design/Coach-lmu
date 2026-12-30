"""Setup trials: what the tyres recorded, and whether a change made the driver faster (ADR-0017). Pure."""

from __future__ import annotations

import math
from array import array
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from coach_lmu.core import track
from coach_lmu.core.laps import LapTrace
from coach_lmu.sources.base import WHEEL_FIELDS, CarState, Event, TelemetrySample

WHEELS = ("Anteriore sinistra", "Anteriore destra", "Posteriore sinistra", "Posteriore destra")


@dataclass(frozen=True)
class Tyre:
    wheel: str
    inside: float | None         # tread temperature, Celsius: side towards the middle of the car
    middle: float | None
    outside: float | None
    pressure: float | None       # kPa
    wear_per_lap: float | None   # share of the tyre


def tyres(events: Iterable[Event], cfg: dict) -> list[Tyre]:
    """Means over the full laps of the recording (first and last lap left out); implausible values become None."""
    lap, states = None, {}
    for e in events:
        if isinstance(e, TelemetrySample):
            lap = e.lap_number
        elif isinstance(e, CarState) and lap is not None:
            states.setdefault(lap, array("f")).extend(e.wheels)      # 32 bits, as recorded
    laps = sorted(states)[1:-1]
    if not laps:
        return []
    data = [np.array(states[n], dtype=float).reshape(-1, 4, len(WHEEL_FIELDS)) for n in laps]
    all_ = np.concatenate(data)
    col = WHEEL_FIELDS.index

    def mean(w: int, name: str, lo: float, hi: float, shift: float = 0.0) -> float | None:
        v = float(np.mean(all_[:, w, col(name)])) + shift
        return v if math.isfinite(v) and lo <= v <= hi else None

    t_lo, t_hi = cfg["tyre_temp_range_c"]
    p_lo, p_hi = cfg["tyre_pressure_range_kpa"]
    out = []
    for w, name in enumerate(WHEELS):
        # the game's left/right are the car's: on a left wheel the inside is its right edge
        sides = ("surface_right", "surface_center", "surface_left") if w % 2 == 0 else (
            "surface_left", "surface_center", "surface_right")
        t = [mean(w, s, t_lo, t_hi, -273.15) for s in sides]
        worn = [float(d[0, w, col("wear")] - d[-1, w, col("wear")]) for d in data]
        worn = [x for x in worn if 0 <= x < 0.5]                     # a tyre change is not wear
        out.append(Tyre(name, *t, mean(w, "pressure", p_lo, p_hi), float(np.median(worn)) if worn and any(worn) else None))
    return out


@dataclass(frozen=True)
class Verdict:
    kind: str                    # "no_base" | "waiting" | "track" | "fuel" | "better" | "worse" | "unclear"
    change_s: float | None = None        # typical lap after minus before
    noise_s: float | None = None         # differences below this mean nothing
    laps: int = 0                        # laps driven after the change
    before: dict | None = None           # the track then and now, for "track"
    after: dict | None = None
    unsure: bool = False                 # grip or temperature not recorded for some of the laps


def verdict(before: list[LapTrace], after: list[LapTrace], cfg: dict) -> Verdict:
    """Is the typical lap different by more than the spread of the laps explains?"""
    n = cfg["min_laps"]
    if len(before) < n:
        return Verdict("no_base", laps=len(after))                   # those laps can no longer be driven
    if len(after) < n:
        return Verdict("waiting", laps=len(after))
    was, now = track.typical(before), track.typical(after)
    before, after = track.matched(before, after, cfg)
    if min(len(before), len(after)) < n:
        return Verdict("track", laps=len(after), before=was, after=now)
    unsure = not track.known([*before, *after])
    fuel = [[t.meta["fuel"] for t in laps if t.meta.get("fuel") is not None] for laps in (before, after)]
    a, b = (np.array([t.lap_time for t in laps]) for laps in (before, after))
    change = float(np.median(b) - np.median(a))
    noise = cfg["noise_factor"] * math.sqrt(a.var(ddof=1) / len(a) + b.var(ddof=1) / len(b))
    noise = max(noise, cfg["min_change_s"])
    if all(fuel) and abs(float(np.median(fuel[0]) - np.median(fuel[1]))) > cfg["max_fuel_difference"]:
        return Verdict("fuel", change, noise, len(after), unsure=unsure)
    return Verdict("unclear" if abs(change) < noise else "better" if change < 0 else "worse", change, noise, len(after),
                   unsure=unsure)
