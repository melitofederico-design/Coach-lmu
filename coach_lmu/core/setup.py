"""Setup trials: what the tyres recorded, and whether a change made the driver faster (ADR-0017). Pure."""

from __future__ import annotations

import math
from array import array
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

import numpy as np

from coach_lmu.core import heat, track
from coach_lmu.core.laps import LapTrace
from coach_lmu.sources.base import CAR_FIELDS, WHEEL_FIELDS, CarState, Event, TelemetrySample

WHEELS = ("Anteriore sinistra", "Anteriore destra", "Posteriore sinistra", "Posteriore destra")


@dataclass(frozen=True)
class Tyre:
    wheel: str
    inside: float | None         # tread temperature, Celsius: side towards the middle of the car
    middle: float | None
    outside: float | None
    pressure: float | None       # kPa
    wear_per_lap: float | None   # share of the tyre


@dataclass(frozen=True)
class OwnWindow:
    """Lowest and highest carcass temperature of each wheel in the driver's fastest laps."""

    laps: int
    wheels: tuple[tuple[float, float], ...]


def own_window(times: dict[int, float], by_lap: dict[int, tuple[float, ...]], cfg: dict) -> OwnWindow | None:
    """No table holds for every car, track and tyre: this one is measured. None with too few laps."""
    known = {n: t for n, t in times.items() if n in by_lap}
    if not known:
        return None
    limit = min(known.values()) * (1 + cfg["own_window_share"])
    fast = [by_lap[n] for n, t in known.items() if t <= limit]
    if len(fast) < cfg["min_laps"]:
        return None
    return OwnWindow(len(fast), tuple((min(w), max(w)) for w in zip(*fast)))


@dataclass(frozen=True)
class Facts:
    """What the car's own sensors say about the last session. None: not published, or not plausible."""

    abs_share: float | None = None                   # of the time under hard braking
    tc_share: float | None = None                    # of the time on the throttle at low speed
    wear: tuple[float, float] | None = None          # share of a tyre per lap, front and rear
    carcass: tuple[tuple[float, ...], ...] = ()      # Celsius, mean of each lap of the longest stint, per wheel
    lowest: tuple[float, float] | None = None        # metres, front and rear
    by_lap: dict[int, tuple[float, ...]] = field(default_factory=dict)       # lap number -> carcass per wheel
    balance: heat.HeatBalance | None = None
    optimal: tuple[float, ...] | None = None         # Celsius per wheel, as published for the tyres of that stint
    own: OwnWindow | None = None                     # filled in by who knows the lap times


def tyres(events: Iterable[Event], cfg: dict) -> list[Tyre]:
    return car_data(events, cfg)[0]


def car_data(events: Iterable[Event], cfg: dict) -> tuple[list[Tyre], Facts | None]:
    """Over the full laps of the recording (first and last lap left out)."""
    last, states = None, {}
    for e in events:
        if isinstance(e, TelemetrySample):
            last = e
        elif isinstance(e, CarState) and last is not None:
            row = states.setdefault(last.lap_number, array("f"))      # 32 bits, as recorded
            row.extend((last.brake, last.throttle, last.speed))
            row.extend(e.car)
            row.extend(e.wheels)
    laps = sorted(states)[1:-1]
    if not laps:
        return [], None
    head = 3 + len(CAR_FIELDS)
    shaped = lambda n: np.array(states[n], dtype=float).reshape(-1, head + 4 * len(WHEEL_FIELDS))
    rows = [shaped(n) for n in laps]
    wheels = _tyres([r[:, head:].reshape(-1, 4, len(WHEEL_FIELDS)) for r in rows], cfg)
    facts = _facts(np.concatenate([r[:, :head] for r in rows]), wheels, cfg)
    warm = [(n, _carcass(shaped(n), head, cfg)) for n in sorted(states)[:-1]]       # the first lap warms the tyres up: it counts
    warm = [x for x in warm if x[1] is not None]
    stint = longest_stint(warm, cfg["new_tyres_drop_c"])
    on_them = [n for n, t in warm if any(t is x for x in stint)]
    best = _optimal(np.concatenate([shaped(n) for n in on_them]), head, cfg) if on_them else None
    return wheels, replace(facts, by_lap=dict(warm), carcass=stint, balance=heat.balance(stint, cfg), optimal=best)


def _optimal(rows: np.ndarray, head: int, cfg: dict) -> tuple[float, ...] | None:
    """Already in Celsius, unlike the other temperatures."""
    t = np.median(rows[:, head:].reshape(-1, 4, len(WHEEL_FIELDS))[:, :, WHEEL_FIELDS.index("optimal")], axis=0)
    lo, hi = cfg["optimal_range_c"]
    return tuple(float(x) for x in t) if np.all((lo <= t) & (t <= hi)) else None


def _carcass(rows: np.ndarray, head: int, cfg: dict) -> tuple[float, ...] | None:
    rows = rows[rows[:, 2] > cfg["moving_speed"]]
    if len(rows) < cfg["min_states"]:
        return None
    t = rows[:, head:].reshape(-1, 4, len(WHEEL_FIELDS))[:, :, WHEEL_FIELDS.index("carcass")].mean(axis=0) - 273.15
    lo, hi = cfg["tyre_temp_range_c"]
    return tuple(float(x) for x in t) if np.all((lo <= t) & (t <= hi)) else None


def longest_stint(laps: list[tuple[int, tuple[float, ...]]], drop: float) -> tuple[tuple[float, ...], ...]:
    """The most laps in a row on the same tyres: colder by ``drop`` than the lap before, they are other tyres."""
    best, now, before = [], [], None
    for n, t in laps:
        if before is not None and (n != before[0] + 1 or sum(t) / 4 < sum(before[1]) / 4 - drop):
            now = []
        now.append(t)
        before = n, t
        if len(now) >= len(best):                        # of two as long, the later
            best = list(now)
    return tuple(best)


def carcass_window(car: str, cfg: dict) -> tuple[float, float] | None:
    """The indicative window for the class named in ``car``; None for a class without one."""
    return next((tuple(w) for name, w in cfg["carcass_window_c"].items() if name.lower() in car.lower()), None)


def _facts(rows: np.ndarray, wheels: list[Tyre], cfg: dict) -> Facts:
    brake, gas, speed = rows[:, 0], rows[:, 1], rows[:, 2]
    car = lambda name: rows[:, 3 + CAR_FIELDS.index(name)]
    moving = speed > cfg["moving_speed"]

    def share(active: str, level: str, when: np.ndarray) -> float | None:
        when = when & moving & (car(level) > 0)              # level 0: off, or a car without it
        return float(np.mean(car(active)[when] > 0)) if when.sum() >= cfg["min_states"] else None

    def pair(values: list[float | None]) -> tuple[float, float] | None:
        return None if None in values else (float(np.mean(values[:2])), float(np.mean(values[2:])))

    low = tuple(float(car(k)[moving].min()) if moving.any() else 0.0 for k in ("front_ride_height", "rear_ride_height"))
    return Facts(share("abs_active", "abs", brake > cfg["hard_brake"]),
                 share("tc_active", "tc", (gas > cfg["traction_throttle"]) & (speed < cfg["traction_max_speed"])),
                 pair([t.wear_per_lap for t in wheels]), lowest=low if any(low) else None)


def _tyres(data: list[np.ndarray], cfg: dict) -> list[Tyre]:
    """One array per lap: samples x 4 wheels x fields. Implausible means become None."""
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
