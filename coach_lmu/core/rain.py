"""Slicks or wets: from how much water on the line which tyre was faster, on the driver's own laps (ADR-0032). Pure.

Only amounts of water on which both tyres were driven are compared. In between and beyond nothing is made up.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field, replace

from coach_lmu.core.pitwall import Call
from coach_lmu.core.race import median


def is_wet(compound: str) -> bool:
    return "wet" in compound.lower()


@dataclass(frozen=True)
class WaterLap:
    water: float                       # 0..1, average on the racing line
    lap_s: float
    compound: str


@dataclass(frozen=True)
class Band:
    """Laps driven with a similar amount of water."""
    low: float
    high: float
    slicks: int                        # laps
    wets: int
    slick_s: float | None              # usual lap; None: too few laps
    wet_s: float | None

    @property
    def gain(self) -> float | None:
        """Seconds a lap gained with the wets; negative: the slicks are faster."""
        return None if self.slick_s is None or self.wet_s is None else self.slick_s - self.wet_s


@dataclass(frozen=True)
class Tyres:
    bands: list[Band] = field(default_factory=list)
    slick: str = "Medium"              # the dry tyre used the most

    @property
    def compared(self) -> list[Band]:
        return [b for b in self.bands if b.gain is not None]

    def gain(self, water: float) -> float | None:
        """At this much water; more water than ever compared counts as the most compared one when the wets already won there."""
        both = self.compared
        for b in both:
            if b.low <= water < b.high:
                return b.gain
        if both and water >= both[-1].high and both[-1].gain > 0:
            return both[-1].gain
        if both and water < both[0].low and both[0].gain < 0:
            return both[0].gain
        return None


def compare(laps: list[WaterLap], cfg: dict) -> Tyres:
    """On a dry track there is nothing to compare; wets there are also what LMU says by mistake at the start (Q18)."""
    slicks = Counter(lap.compound for lap in laps if lap.compound and not is_wet(lap.compound))
    step, groups = cfg["band"], {}
    for lap in laps:
        if lap.water >= cfg["least_water"] and lap.compound:
            groups.setdefault(math.floor(lap.water / step + 1e-9), ([], []))[is_wet(lap.compound)].append(lap.lap_s)
    usual = lambda v: median(v) if len(v) >= cfg["min_laps"] else None
    return Tyres([Band(k * step, (k + 1) * step, len(s), len(w), usual(s), usual(w)) for k, (s, w) in sorted(groups.items())],
                 slicks.most_common(1)[0][0] if slicks else "Medium")


@dataclass(frozen=True)
class Fit:
    """The tyres on the car are the wrong ones for this water."""
    name: str                          # what to mount
    gain_s: float                      # a lap
    now: bool                          # worth a stop of its own; False: at the next one


class RainWatch:
    """Compares the tyres on the car with the water, once a lap."""

    def __init__(self, cfg: dict, stop_s: float, tyre_s: float) -> None:
        self.cfg = cfg
        self.cost = stop_s + (tyre_s if tyre_s > 0 else cfg["unknown_tyre_s"])
        self.tyres = Tyres()
        self.water, self.compound = 0.0, ""
        self._held: tuple[bool, int] | None = None           # wets needed, since this lap

    def _fit(self, c: Call) -> Fit | None:
        gain = self.tyres.gain(self.water)
        on_wets = is_wet(self.compound)
        if gain is None or not self.compound or abs(gain) < self.cfg["min_gain_lap_s"] or (gain > 0) == on_wets:
            self._held = None
            return None
        need = gain > 0
        if self._held is None or self._held[0] != need:
            self._held = (need, c.lap)
        if c.lap - self._held[1] < self.cfg["sure_laps"] - 1:
            return None
        until = c.laps_left if c.box is None else min(c.laps_left, c.box - c.lap + 1)       # laps on the wrong tyres
        now = abs(gain) * (until - 1) - self.cost >= self.cfg["min_gain_s"]
        if c.box is None and not now:
            return None                                      # no other stop, and one is not worth it
        return Fit("Wet" if need else self.tyres.slick, abs(gain), now)

    def apply(self, c: Call | None) -> Call | None:
        """The call with the tyres in it. A stop made earlier leaves with enough for as long as possible."""
        if c is None:
            self._held = None
            return None
        c = replace(c, water=self.water)
        fit = self._fit(c)
        if fit is None:
            return c
        if not fit.now:
            return replace(c, tyres=True, fit=fit)
        rest = c.laps_left - 1
        fill = min(1.0, (min(c.most, rest) + c.reserve) * c.share)
        stops = max(c.stops_left, 1 + max(0, math.ceil((rest - c.most) / c.most)))
        return replace(c, box=c.lap, window=(c.lap, c.lap), stops_left=stops, tyres=True, fill=fill, fit=fit)
