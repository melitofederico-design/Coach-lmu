"""What is said about the race and the cars around (ADR-0016). Pure.

- Fuel or energy running low: a normal message, spoken on a straight.
- A faster class coming from behind: a few words, never while braking.
- A car alongside: two words at once, because later they are useless.
"""

from __future__ import annotations

from coach_lmu.coaching import messages_it as M
from coach_lmu.core.race import RaceInfo, median
from coach_lmu.sources.base import RaceCar, RaceFrame

TRAFFIC_MODES = ("off", "classes", "all")


class RaceCoach:
    def __init__(self, race_cfg: dict, traffic_cfg: dict, mode: str = "classes") -> None:
        self.rcfg, self.t, self.mode = race_cfg, traffic_cfg, mode
        self.reset()

    def reset(self) -> None:
        self._et = -1e9
        self._warned: set[int] = set()
        self._announced: set[int] = set()
        self._gaps: dict[int, float] = {}
        self._last_class_et = -1e9
        self._sides: frozenset[str] = frozenset()
        self._side_seen = -1e9

    def fuel_warning(self, info: RaceInfo) -> str | None:
        """Once per threshold; armed again after a refill."""
        s = info.limit
        if s.laps is None:
            return None
        self._warned = {n for n in self._warned if s.laps < n + 1}
        due = [n for n in self.rcfg["warn_laps"] if s.laps < n + 1 and n not in self._warned]
        if not info.race or not due or (s.spare is not None and s.spare >= 0):
            return None
        self._warned.update(due)
        return M.fuel_laps(int(s.laps), s is info.energy)

    def _faster(self, cars: tuple[RaceCar, ...], mine: str) -> set[str]:
        best: dict[str, list[float]] = {}
        for c in cars:
            if c.best_lap > 0:
                best.setdefault(c.vclass, []).append(c.best_lap)
        own = median(best.get(mine, []))
        return {k for k, v in best.items() if own and k != mine and median(v) < own * self.t["faster_class"]}

    def _side_now(self, cars, me) -> frozenset[str]:
        t = self.t
        return frozenset("left" if c.left_m > 0 else "right" for c in cars
                         if not c.player and not c.in_pits and abs(c.ahead_m) <= t["side_ahead_m"]
                         and t["side_min_m"] <= abs(c.left_m) <= t["side_max_m"])

    def traffic(self, f: RaceFrame, can_speak: bool, braking: bool) -> str | None:
        """The words to say now, if any. What cannot be said now is tried again at the next update."""
        if f.et < self._et:
            self.reset()
        self._et = f.et
        me = next((c for c in f.cars if c.player), None)
        if self.mode == "off" or me is None or me.in_pits or me.speed < self.t["min_speed_ms"]:
            self._sides = frozenset()
            return None
        if self.mode == "all":
            now = self._side_now(f.cars, me)
            if now:
                self._side_seen = f.et
                if now - self._sides and can_speak:
                    self._sides = self._sides | now
                    return M.side(now)
                if now < self._sides:
                    self._sides = now                        # one side is free: not worth a word
            elif self._sides and f.et - self._side_seen >= self.t["side_clear_s"] and can_speak:
                self._sides = frozenset()
                return M.SIDE_CLEAR
        faster = self._faster(f.cars, me.vclass)
        due = []
        for c in f.cars:
            if c.vclass not in faster or c.in_pits or c.speed < self.t["min_speed_ms"]:
                continue
            gap = ((me.lap_dist - c.lap_dist) % f.track_length) / c.speed if f.track_length > 0 else 1e9
            closing = gap < self._gaps.get(c.car, -1.0)
            self._gaps[c.car] = gap
            if gap > self.t["clear_s"]:
                self._announced.discard(c.car)
            elif gap <= self.t["approach_s"] and closing and c.car not in self._announced:
                due.append((gap, c))
        if due and can_speak and not braking and f.et - self._last_class_et >= self.t["min_interval_s"]:
            gap, c = min(due, key=lambda gc: gc[0])
            self._announced.update(x.car for _, x in due)
            self._last_class_et = f.et
            return M.faster_class(c.vclass, gap)
        return None
