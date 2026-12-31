"""The race of the team's car while somebody else drives: load on board, then the same pit wall (ADR-0033). Pure.

What the game says is used when it moves like a real load. Otherwise the load is worked out from the laps since the
last stop and the consumption of the driver at the wheel, and is called an estimate.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from coach_lmu.core.pitwall import Call, PitWall
from coach_lmu.core.race import RaceTracker
from coach_lmu.core.rain import RainWatch
from coach_lmu.core.strategy import Race
from coach_lmu.sources.base import RaceFrame


class TeamLoad:
    """How full the car is, as a share of what limits the stint."""

    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.reset()

    def reset(self) -> None:
        self.left: float | None = None                       # None: not known yet
        self.read = False                                    # from the game, not worked out
        self._at: float | None = None                        # laps driven, with the part of this one
        self._first: float | None = None                     # first value published, to see it move
        self._real = False
        self._stood: float | None = None                     # standing in the pits since
        self._filled = False

    def set(self, share: float) -> None:
        """Said by the driver, who reads it in the game."""
        self.left = min(1.0, max(0.0, share))

    def update(self, f: RaceFrame, speed: float, q: Race, fill: float) -> None:
        me = next(c for c in f.cars if c.player)
        part = min(1.0, max(0.0, me.lap_dist / f.track_length)) if f.track_length > 0 else 0.0
        at = me.laps + part
        moved = at - self._at if self._at is not None else 0.0
        self._at = at if self._at is None else max(self._at, at)
        published = f.energy if q.energy_pct > 0 else f.fuel / f.fuel_capacity if f.fuel_capacity > 0 else 0.0
        if 0 < published <= 1.0:
            if self._first is None:
                self._first = published
            self._real = self._real or abs(published - self._first) > self.cfg["real_load_moves"]
        self.read = self._real and 0 < published <= 1.0
        if self.read:
            use = q.energy_pct / 100 if q.energy_pct > 0 else q.fuel_l / f.fuel_capacity
            self.left = min(1.0, published * q.share / use) if use > 0 else published
            return
        if self.left is None and me.laps == 0 and f.phase <= 5 and at < 1.0:
            self.left = 1.0                                  # the start of the race
        if self.left is not None and 0 < moved < 2:
            self.left = max(0.0, self.left - moved * q.share)
        if not me.in_pits:
            self._stood, self._filled = None, False
        elif speed < self.cfg["standing_ms"]:
            self._stood = f.et if self._stood is None else self._stood
            if not self._filled and f.et - self._stood >= self.cfg["stop_least_s"]:
                self._filled = True
                self.left = fill                             # as the wall asked for
        else:
            self._stood = None


@dataclass(frozen=True)
class TeamCall:
    call: Call | None
    driver: str | None                 # who should be at the wheel
    left: float | None                 # load on board; None: not known
    read: bool                         # from the game
    stops: int


class TeamWall:
    def __init__(self, race: Race, cfg: dict) -> None:
        self.cfg = cfg
        self.tracker = RaceTracker(cfg["race"])
        self.load = TeamLoad(cfg["team"])
        self.wall = PitWall(race, cfg["pit_wall"])
        self.rain = RainWatch(cfg["rain"], race.stop_s, race.tyre_s)
        self.call: Call | None = None
        self._key: tuple | None = None
        self._again = False

    def set_race(self, race: Race) -> None:
        if race != self.wall.r:
            self.wall.r, self._again = race, True
            self.rain.cost = RainWatch(self.cfg["rain"], race.stop_s, race.tyre_s).cost

    def set_driver(self, name: str | None) -> None:
        if name != self.wall.driver:
            self.wall.driver, self._again = name, True
            self.wall.forget_pace()

    def set_load(self, share: float) -> None:
        self.load.set(share)
        self._again = True

    @property
    def base(self) -> Race:
        return self.wall.r.of(self.wall.at_the_wheel)

    def update(self, f: RaceFrame, speed: float, water: float, compound: str, driving: bool) -> tuple[TeamCall, bool]:
        """(now, whether the call was made again)"""
        me = next(c for c in f.cars if c.player)
        key = (f.session, me.car, round(f.track_length))
        if key != self._key:
            self._key = key
            self.load.reset()
        q = self.base
        fill = self.call.fill if self.call is not None and self.call.box is not None else 1.0
        if driving:                                          # everything is published for one's own car
            use = q.energy_pct / 100 if f.energy > 0 and q.energy_pct > 0 else 0.0
            cap = f.fuel_capacity if f.fuel_capacity > 0 else q.tank_l
            laps = min(x for x in (f.energy / use if use else None, f.fuel / q.fuel_l) if x is not None)
            self.load.set(laps * max(use, q.fuel_l / cap))
        else:
            self.load.update(f, speed, q, fill)
        now = lambda: TeamCall(self.call, self.wall.at_the_wheel, self.load.left, self.load.read or driving, self.wall.stops)
        if f.session < 10:
            self.call = None
            return now(), False
        if self.load.left is None:                           # the stops still have to be counted from now on
            self.call = None
            return now(), False
        laps = self.load.left / q.share
        if not driving:
            f = replace(f, fuel=laps * q.fuel_l, fuel_capacity=q.tank_l, energy=laps * q.energy_pct / 100)
        if self._again:
            self._again = False
            self.wall.call = None                            # made again at once, not at the next lap
        changed = self.wall.update(f, self.tracker.update(f))
        if changed:
            self.rain.water, self.rain.compound = water, compound
            self.call = self.rain.apply(self.wall.call)
        elif self.wall.call is None:
            self.call = None
        return now(), changed
