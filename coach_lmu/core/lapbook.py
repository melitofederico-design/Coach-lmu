"""The laps just driven and the time won or lost in each sector, for the HUD. Pure, O(1) per sample."""

from __future__ import annotations

from dataclasses import dataclass, replace

from coach_lmu.sources.base import ScoringSample

OFFICIAL_S = 0.1                     # the game's lap time replaces ours only if they are this close


@dataclass(frozen=True)
class LapRow:
    lap: int
    time_s: float
    valid: bool
    pit: bool                        # touched the pit lane: out lap or in lap


class LapBook:
    def __init__(self, keep: int) -> None:
        self.keep = keep
        self.reset()

    def reset(self) -> None:
        self.laps: tuple[LapRow, ...] = ()               # newest first
        self.best: float | None = None                   # of the valid laps of the session, also those no longer listed
        self.sector: int | None = None                   # 0, 1, 2
        self.sectors: tuple[float | None, ...] = (None, None, None)     # s vs reference; after ``sector``: last lap's
        self._lap: int | None = None
        self._start: float | None = None                 # None: the start of this lap was not seen
        self._pit = self._invalid = False
        self._in_pits = False
        self._base: float | None = None                  # delta at the start of the sector
        self._ref: object = None

    def on_scoring(self, s: ScoringSample) -> None:
        self._in_pits = s.in_pits
        self._pit |= s.in_pits
        if self.laps and s.last_lap_time > 0 and abs(s.last_lap_time - self.laps[0].time_s) < OFFICIAL_S:
            self.laps = (replace(self.laps[0], time_s=s.last_lap_time), *self.laps[1:])
            self._best()

    def _best(self) -> None:
        r = self.laps[0]
        if r.valid and not r.pit:
            self.best = r.time_s if self.best is None else min(self.best, r.time_s)

    def on_sample(self, t: float, lap: int, raw_sector: int, delta: float | None, invalid: bool, ref: object) -> None:
        if lap != self._lap:
            if self._lap is not None:
                if self._start is not None and lap == self._lap + 1:
                    self.laps = (LapRow(self._lap, t - self._start, not self._invalid, self._pit), *self.laps)[:self.keep]
                    self._best()
                self._start = t
            self._lap, self._pit = lap, self._in_pits
            self.sector = None
        self._invalid = invalid
        sector = raw_sector & 3                          # the sign bit says pit lane
        if sector > 2:
            return
        if sector != self.sector:
            seen = self.sector is not None or self._start == t
            self.sector = sector
            self._base = (0.0 if sector == 0 else delta) if seen else None      # at the line the delta is zero
            self._ref = ref
            self._set(None)
        elif ref is not self._ref:                       # another reference: this sector cannot be compared
            self._ref, self._base = ref, None
            self._set(None)
        if delta is not None and self._base is not None:
            self._set(delta - self._base)

    def _set(self, value: float | None) -> None:
        i = self.sector
        self.sectors = tuple(value if k == i else v for k, v in enumerate(self.sectors))
