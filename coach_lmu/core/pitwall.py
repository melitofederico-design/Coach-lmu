"""The pit wall: the plan made again at every lap with what is really happening (ADR-0031). Pure.

Reads only. It never decides for the driver and never changes anything in the game.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING

from coach_lmu.core.race import RaceInfo, median
from coach_lmu.core.strategy import Race, parse_drivers, plan
from coach_lmu.sources.base import RaceFrame

if TYPE_CHECKING:
    from coach_lmu.core.rain import Fit

GREEN, SAFETY_CAR = 5, 6               # mGamePhase


@dataclass(frozen=True)
class Lico:
    save: float                        # share to save on the usual consumption
    target: float                      # per lap: percent of energy, or litres
    energy: bool
    stops: int                         # still to make if it works


@dataclass(frozen=True)
class Call:
    lap: int                           # being driven, from 1
    laps_left: int                     # to the finish, with this one
    stops_left: int
    box: int | None                    # come in at the end of this lap; None: no stop needed
    window: tuple[int, int] | None     # the same number of stops if you come in at the end of one of these laps
    fill: float                        # how full to leave the pits, 0..1
    tyres: bool
    driver: str | None                 # who gets in at the next stop, from the plan; None: the same or unknown
    used: float                        # per lap, percent of energy or litres: what limits the stint
    energy: bool
    lico: Lico | None = None
    measured: bool = True              # False: still the numbers of the plan
    safety_car: bool = False
    most: int = 1                      # laps of a full load
    share: float = 0.0                 # of a full load, per lap
    reserve: float = 0.0               # laps left on board at a stop
    water: float = 0.0                 # on the racing line, 0..1
    fit: "Fit | None" = None           # other tyres are faster on this water (core/rain.py)


@dataclass(frozen=True)
class _Way:
    stops: int
    laps: int
    lost: float
    reach: float                       # laps from the start of this one that the load on board lasts
    most: int                          # laps of a full load, for who drives next
    share: float                       # of a full load that a lap of the next driver takes
    rest: int                          # laps that the loads taken at the stops to come last


class PitWall:
    def __init__(self, race: Race, cfg: dict) -> None:
        self.r, self.cfg = race, cfg
        self._planned: tuple[Race, list] | None = None
        self.driver: str | None = None                       # at the wheel; None: who the plan says
        self.reset()

    def reset(self) -> None:
        self.call: Call | None = None
        self.stops = 0                                       # made
        self._key: tuple | None = None
        self._name: str | None = None
        self._et = -1e9
        self._laps: int | None = None
        self._in_pits = self._filled = False
        self._load = 0.0
        self._clean = False                                  # this lap: green all along and out of the pits
        self._pace: deque = deque(maxlen=self.cfg["pace_laps"])
        self._start: tuple[float, float] | None = None       # fuel and energy when this lap began
        self._used: deque = deque(maxlen=self.cfg["average_laps"])       # of clean laps, since saving began or ended
        self._usual: tuple[float, float] | None = None       # fuel and energy per lap when not saving
        self._saving = self._works = False                   # asked to save; and it is enough

    # -- who drives --------------------------------------------------------------
    def _order(self) -> list[str | None]:
        """From the stint under way on, as planned."""
        if self._planned is None or self._planned[0] is not self.r:
            p = plan(self.r)
            self._planned = (self.r, [s.driver for s in p.stints] if p is not None else [])
        names = self._planned[1]
        return names[self.stops:] or names[-1:] or [None]

    def forget_pace(self) -> None:
        self._used.clear(), self._pace.clear()
        self._usual, self._saving, self._works = None, False, False
        self._start, self._clean = None, False

    @property
    def at_the_wheel(self) -> str | None:
        return self.driver or self._order()[0]

    def _way_people(self, share: float, left: float, done: float, end: float, laps_max: int | None, pace: float) -> _Way | None:
        """Like ``_way``, with a stint for each driver as long as his own consumption allows."""
        base, order = self.r.of(self.at_the_wheel), self._order()
        slower = max(1.0, pace / base.lap_s)                 # rain slows everybody down
        reach = left / share + done - self.r.reserve_laps
        cut = lambda laps, before: max(1, laps if laps_max is None else min(laps, laps_max - before))
        need = cut(math.ceil(end / pace + done - 1e-9), 0)
        if need + self.cfg["finish_sure_laps"] <= left / share + done:
            return _Way(0, need, 0.0, reach, max(1, base.stint_laps), share, 0)
        laps = max(1, math.floor(reach + 1e-9))
        t, lost, rest, following = (laps - done) * pace, 0.0, 0, None
        for n in range(1, 200):
            q = self.r.of(order[min(n, len(order) - 1)])
            if q.stint_laps < 1:
                return None
            following = following or q
            stop = self.r.standing(self.stops + n) + self.r.refuel_s * q.stint_laps * q.share
            t, lost, rest = t + stop, lost + stop, rest + q.stint_laps
            need = cut(math.ceil((end - t) / (q.lap_s * slower) - 1e-9), laps)
            if need <= q.stint_laps:
                return _Way(n, laps + need, lost, reach, following.stint_laps, following.share, rest)
            t, laps = t + q.stint_laps * q.lap_s * slower, laps + q.stint_laps
        return None

    # -- one lap plan ------------------------------------------------------------
    def _way(self, share: float, left: float, done: float, end: float, laps_max: int | None, pace: float) -> _Way | None:
        """The fewest stops from here to the finish. ``left``: load on board, as a share; ``done``: of the lap under way."""
        if self.r.each:
            return self._way_people(share, left, done, end, laps_max, pace)
        r = self.r
        most = math.floor(1 / share - r.reserve_laps + 1e-9)
        if most < 1:
            return None
        reach = left / share + done - r.reserve_laps
        lost = 0.0
        for n in range(0, 200):
            if n:
                lost += r.standing(self.stops + n)
            laps = 1
            for _ in range(10):                              # more laps need more fuel, which takes time
                fill = max(0.0, (laps - done + r.reserve_laps) * share - left) if n else 0.0
                new = max(1, math.ceil((end - lost - r.refuel_s * fill) / pace + done - 1e-9))
                new = new if laps_max is None else max(1, min(new, laps_max))
                if new == laps:
                    break
                laps = new
            if laps + self.cfg["finish_sure_laps"] <= left / share + done if n == 0 else laps <= max(0, math.floor(reach + 1e-9)) + n * most:
                return _Way(n, laps, lost + r.refuel_s * fill, reach, most, share, n * most)
        return None

    def _save(self, now: _Way, share: float, args: tuple) -> tuple[float, _Way] | None:
        """The least saving that takes a stop away, if it pays."""
        most = self.r.lico_save_pct / 100
        k = 1
        while k * self.cfg["save_step"] <= most + 1e-9:
            save = k * self.cfg["save_step"]
            w = self._way(share * (1 - save), *args)
            if w is not None and w.stops < now.stops:
                cost = self.r.lico_cost_s * save / most * w.laps
                return (save, w) if now.lost - w.lost - cost >= self.cfg["min_gain_s"] else None
            k += 1
        return None

    def _driver(self) -> str | None:
        p = plan(self.r)
        i = self.stops + 1
        if p is None or i >= len(p.stints) or not parse_drivers(self.r.drivers):
            return None
        return p.stints[i].driver if p.stints[i].driver != p.stints[i - 1].driver else None

    def _per_lap(self, f: RaceFrame) -> tuple[tuple[float, float], bool]:
        """(fuel, energy) and whether it was measured in this race."""
        if len(self._used) >= self.cfg["min_laps"]:
            now = tuple(sum(u[i] for u in self._used) / len(self._used) for i in (0, 1))
            if not self._saving:
                self._usual = now
            return now, True
        if self._usual is not None:                          # just began or ended saving
            return self._usual, True
        base = self.r.of(self.at_the_wheel) if self.r.each else self.r
        return (base.fuel_l, base.energy_pct if f.energy > 0 else 0.0), False

    def _make(self, f: RaceFrame, info: RaceInfo, me) -> Call | None:
        cap = f.fuel_capacity if f.fuel_capacity > 0 else self.r.tank_l
        (fuel, energy), measured = self._per_lap(f)
        by_energy = energy / 100 > fuel / cap
        share = max(fuel / cap, energy / 100)
        if share <= 0 or info.end_s is None and f.max_laps is None:
            return None
        left = min(x * share / u for x, u in ((f.fuel, fuel), (f.energy * 100, energy)) if u > 0)
        done = min(1.0, max(0.0, me.lap_dist / f.track_length)) if f.track_length > 0 else 0.0
        typed = self.r.of(self.at_the_wheel).lap_s if self.r.each else None      # the best lap may be of another driver
        pace = median(self._pace) or typed or (me.best_lap if me.best_lap > 0 else self.r.lap_s)
        laps_max = None if f.max_laps is None else max(1, f.max_laps - me.laps)
        end = info.end_s if info.end_s is not None else laps_max * pace * 10
        args = (left, done, end, laps_max, pace)

        usual = max(self._usual[0] / cap, self._usual[1] / 100) if self._usual is not None else share
        now, push = self._way(share, *args), self._way(usual, *args)
        if now is None or push is None:
            return None
        found = self._save(push, usual, args) if measured and push.stops else None
        if self._saving != (found is not None):
            self._used.clear()
            self._works = False
        self._saving = found is not None
        lico = None
        if found is not None:
            save, w = found
            unit = 100 if by_energy else cap
            lico = Lico(save, usual * (1 - save) * unit, by_energy, w.stops)
            slack = self.cfg["target_lost" if self._works else "target_met"]
            self._works = share <= usual * (1 - save) * (1 + slack)
            if self._works:
                now = w                                      # it is working: this is the race being driven
        coming_share = now.share if self.r.each else share
        lap = me.laps + 1
        used = share * (100 if by_energy else cap)
        if now.stops == 0:
            return Call(lap, now.laps, 0, None, None, 0.0, False, None, used, by_energy, lico, measured, f.phase == SAFETY_CAR,
                        now.most, coming_share, self.r.reserve_laps)
        old = self.call.box if self.call is not None else None
        last = lap - 1 + now.reach
        box = max(lap, math.floor(last + 1e-9))
        if old is not None and lap <= old < box and last < old + 1 + self.cfg["later_margin_laps"]:
            box = old                                        # a lap later only when there is no doubt
        coming = min(now.most, now.laps - (box - lap + 1))
        spare = self.cfg["finish_margin_laps"] if now.stops == 1 else self.cfg["fill_margin_laps"]       # never one more stop for a drop
        return Call(lap, now.laps, now.stops, box, (min(box, max(lap, lap - 1 + now.laps - now.rest)), box),
                    min(1.0, (coming + self.r.reserve_laps + spare) * coming_share), self.r.new_tyres(self.stops + 1), self._driver(),
                    used, by_energy, lico, measured, f.phase == SAFETY_CAR, now.most, coming_share, self.r.reserve_laps)

    # -- the race as it goes -------------------------------------------------------
    def update(self, f: RaceFrame, info: RaceInfo | None) -> bool:
        """True when ``call`` was made again: at the line, on leaving the pits, when the safety car comes or goes."""
        me = next((c for c in f.cars if c.player), None)
        if me is None or info is None or not info.race or f.phase > SAFETY_CAR:
            changed, self.call = self.call is not None, None
            return changed
        key = (f.session, round(f.track_length))
        if key != self._key or f.et < self._et:
            self.reset()
            self._key = key
            self.stops = max(0, me.stops)                    # the coach may start in the middle of the race
            self._name = self.at_the_wheel
        self._et = f.et
        load = max(f.fuel / f.fuel_capacity if f.fuel_capacity > 0 else 0.0, f.energy)
        if me.in_pits and not self._filled and load > self._load + self.cfg["fill_seen"]:
            self._filled = True
            self.stops += 1
        self._load = min(self._load, load) if me.in_pits and self._in_pits else load
        out = self._in_pits and not me.in_pits
        if out:
            stopped, self._filled = self._filled, False
            if stopped:
                self.driver = None                           # said by hand, for the stint that has just ended
            name = self.at_the_wheel
            if self.r.each and name != self._name:                           # somebody else's consumption and pace
                self.forget_pace()
            self._name = name
        self._in_pits = me.in_pits
        line = self._laps is not None and me.laps > self._laps
        if line:
            if self._clean and me.last_lap > 0:
                self._pace.append(me.last_lap)
                if self._start is not None:
                    self._used.append((self._start[0] - f.fuel, self._start[1] - f.energy * 100))
            self._clean = not me.in_pits
            self._start = (f.fuel, f.energy * 100)
        first = self._laps is None
        self._laps = me.laps
        self._clean = self._clean and f.phase == GREEN and not me.in_pits
        flag = self.call is not None and self.call.safety_car != (f.phase == SAFETY_CAR)
        if f.phase < GREEN or me.in_pits or not (first or line or out or flag or self.call is None):
            return False
        self.call = self._make(f, info, me)
        return True
