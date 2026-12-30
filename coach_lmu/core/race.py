"""Race state from the field: fuel and energy to the finish, gaps and pace in class (ADR-0016). Pure."""

from __future__ import annotations

import math
from collections import defaultdict, deque
from dataclasses import dataclass

from coach_lmu.sources.base import RaceCar, RaceFrame


@dataclass(frozen=True)
class Stock:
    """Fuel (litres) or virtual energy (percent)."""

    left: float
    per_lap: float | None        # None: not enough laps yet
    laps: float | None           # how many laps it lasts
    spare: float | None          # what is left at the finish; negative: missing
    tight: bool = False          # it lasts, but barely


@dataclass(frozen=True)
class Neighbour:
    gap_s: float | None          # None: laps apart
    laps: int
    pace_diff: float | None      # their pace minus yours, s per lap (+ = they are slower)


@dataclass(frozen=True)
class RaceInfo:
    race: bool
    place: int                   # in class
    of: int
    laps_to_go: float | None     # to the finish, from here
    fuel: Stock
    energy: Stock | None         # None: the car does not use it
    ahead: Neighbour | None
    behind: Neighbour | None
    end_s: float | None = None   # to the flag: when the leader crosses the line after the time is up

    @property
    def limit(self) -> Stock:
        """The stock that runs out first."""
        if self.energy is not None and self.energy.laps is not None and (
                self.fuel.laps is None or self.energy.laps < self.fuel.laps):
            return self.energy
        return self.fuel


def median(values) -> float | None:
    v = sorted(values)
    n = len(v)
    return None if not n else (v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2)


def crossings_until(t: float, to_line: float, lap: float) -> int:
    """How many times a car crosses the line up to its first crossing at or after ``t``."""
    return 1 + max(0, math.ceil((t - to_line) / lap - 1e-9))


class RaceTracker:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.reset()

    def reset(self) -> None:
        self._key: tuple | None = None
        self._et = -1e9
        self._laps: dict[int, int] = {}
        self._times: dict[int, deque] = defaultdict(lambda: deque(maxlen=self.cfg["pace_laps"]))
        self._start: tuple[float, float] | None = None       # fuel and energy when this lap began
        self._last = (0.0, 0.0)
        self._clean = False
        self._used: deque = deque(maxlen=self.cfg["average_laps"])

    def _consumption(self, f: RaceFrame, me: RaceCar, new_lap: bool) -> None:
        now = (f.fuel, f.energy * 100.0)
        if me.in_pits or now[0] > self._last[0] + 0.05 or now[1] > self._last[1] + 0.05:
            self._clean = False                              # refilled or in the pits: not a normal lap
        if new_lap:
            if self._start is not None and self._clean and f.phase == 5:
                self._used.append((self._start[0] - now[0], self._start[1] - now[1]))
            self._start, self._clean = now, not me.in_pits
        self._last = now

    def _pace(self, c: RaceCar) -> float | None:
        return median(self._times[c.car]) or (c.best_lap if c.best_lap > 0 else None)

    def _end(self, f: RaceFrame, pace: float | None) -> float | None:
        """The race ends when the leader crosses the line after the time is up; everyone finishes that lap."""
        if f.time_left is None:
            return None
        leader = min(f.cars, key=lambda c: c.place)
        lp = self._pace(leader) or pace
        if not lp or f.track_length <= 0:
            return f.time_left
        lead_line = (1.0 - min(1.0, max(0.0, leader.lap_dist / f.track_length))) * lp
        return lead_line + (crossings_until(f.time_left, lead_line, lp) - 1) * lp

    def _to_go(self, f: RaceFrame, me: RaceCar) -> float | None:
        progress = min(1.0, max(0.0, me.lap_dist / f.track_length)) if f.track_length > 0 else 0.0
        by_laps = f.max_laps - me.laps - progress if f.max_laps is not None else None
        by_time = None
        pace = self._pace(me)
        if f.time_left is not None and pace:
            by_time = crossings_until(self._end(f, pace), (1.0 - progress) * pace, pace) - progress
        known = [max(0.0, v) for v in (by_laps, by_time) if v is not None]
        return min(known) if known else None

    def _stock(self, left: float, i: int, to_go: float | None) -> Stock:
        if len(self._used) < self.cfg["min_laps"]:
            return Stock(left, None, None, None)
        per = sum(u[i] for u in self._used) / len(self._used)
        if per <= 1e-6:
            return Stock(left, None, None, None)
        spare = None if to_go is None else left - per * to_go
        return Stock(left, per, left / per, spare, spare is not None and spare < self.cfg["low_margin_laps"] * per)

    def _neighbour(self, me: RaceCar, c: RaceCar | None) -> Neighbour | None:
        if c is None:
            return None
        laps = abs(c.laps_behind_leader - me.laps_behind_leader)
        mine, theirs = self._pace(me), self._pace(c)
        return Neighbour(None if laps else abs(c.behind_leader - me.behind_leader), laps,
                         theirs - mine if mine and theirs else None)

    def update(self, f: RaceFrame) -> RaceInfo | None:
        me = next((c for c in f.cars if c.player), None)
        if me is None:
            return None
        key = (f.session, me.car, round(f.track_length))
        if key != self._key or f.et < self._et:
            self.reset()
            self._key = key
            self._last = (f.fuel, f.energy * 100.0)
        self._et = f.et
        new_lap = False
        for c in f.cars:
            before = self._laps.get(c.car)
            if before is not None and c.laps == before + 1:
                if c.last_lap > 0 and not c.in_pits:
                    self._times[c.car].append(c.last_lap)
                new_lap = new_lap or c.player
            self._laps[c.car] = c.laps
        self._consumption(f, me, new_lap)
        race = f.session >= 10
        to_go = self._to_go(f, me) if race else None
        rank = sorted((c for c in f.cars if c.vclass == me.vclass and c.place > 0), key=lambda c: c.place)
        i = next((k for k, c in enumerate(rank) if c.player), None)
        return RaceInfo(race, 0 if i is None else i + 1, len(rank), to_go, self._stock(f.fuel, 0, to_go),
                        self._stock(f.energy * 100.0, 1, to_go) if f.energy > 0 else None,
                        self._neighbour(me, rank[i - 1]) if race and i else None,
                        self._neighbour(me, rank[i + 1]) if race and i is not None and i + 1 < len(rank) else None,
                        self._end(f, self._pace(me)) if race else None)
