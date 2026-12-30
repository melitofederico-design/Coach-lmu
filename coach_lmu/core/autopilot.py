"""When the coach starts and stops by itself (ADR-0025). Pure: fed once a second with what the game says."""

from __future__ import annotations

from dataclasses import dataclass

START, STOP = "start", "stop"


@dataclass(frozen=True)
class Presence:
    """The player in the game at one moment. ``at``: monotonic seconds."""
    at: float
    open: bool = False                 # the game publishes its data ...
    alive: bool = False                # ... and its clock moves (no pause, no closed game kept open by another tool)
    driving: bool = False              # in the car, not at the monitor, not driven by the AI
    in_pits: bool = False
    speed: float = 0.0                 # m/s
    race: bool = False


class AutoRule:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self._was_running = self._asked_stop = self._hold = self._moved = False
        self._why, self._since = "", 0.0

    def hold(self) -> None:
        """The start failed: do not try again every second, only after the next time in the pits."""
        self._hold = True

    def update(self, p: Presence, running: bool) -> str | None:
        moving = p.open and p.alive and p.driving and p.speed >= self.cfg["start_speed_ms"]
        parked = p.alive and p.in_pits and not moving
        if not running:
            if self._was_running:
                self._hold = not self._asked_stop            # ended by the driver: not again until back in the pits
                self._asked_stop = self._moved = False
                self._why = ""
            self._was_running = False
            if parked or (p.alive and not p.driving):
                self._hold = False
            return START if moving and not self._hold else None
        self._was_running = True
        if moving:
            self._moved, self._why = True, ""
            return None
        if not self._moved or self._asked_stop:              # started by hand before getting in the car: wait
            return None
        if not p.open or not p.alive:
            why, wait = "frozen", self.cfg["frozen_s"]
        elif not p.driving:
            why, wait = "left", self.cfg["left_s"]
        elif p.in_pits and not p.race:                       # a pit stop does not end a race
            why, wait = "parked", self.cfg["parked_s"]
        else:                                                # stopped on track
            self._why = ""
            return None
        if why != self._why:
            self._why, self._since = why, p.at
        if p.at - self._since < wait:
            return None
        self._asked_stop = True
        return STOP
