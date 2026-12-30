"""A glance at LMU once a second, to know when the driver goes on track. Read-only, own short-lived handle."""

from __future__ import annotations

import time
from typing import Callable

from coach_lmu.core.autopilot import Presence
from coach_lmu.sources.lmu_native import _default_view_opener
from coach_lmu.sources.lmu_reader import LayoutMismatch, LmuReader

_RACE = 10                             # mSession: 10-13 = race
_LOCAL_PLAYER = 0                      # mControl


class LmuWatch:
    def __init__(self, open_view: Callable = _default_view_opener, clock: Callable[[], float] = time.monotonic) -> None:
        self._open_view, self._clock = open_view, clock
        self._last_et: float | None = None

    def read(self) -> Presence:
        now = self._clock()
        try:
            view = self._open_view()                         # opened every time: a handle would keep a closed game alive
        except OSError:
            self._last_et = None
            return Presence(now)
        try:
            snap = LmuReader(view).snapshot()
        except (LayoutMismatch, OSError):
            return Presence(now)
        finally:
            view.close()
        if snap is None:
            return Presence(now, open=True)
        t, v, si = snap.telem, snap.vehicle, snap.scoring_info
        et = t.mElapsedTime if t is not None else si.mCurrentET
        alive = self._last_et is not None and et != self._last_et
        self._last_et = et
        mine = snap.player_has_vehicle and t is not None and v is not None
        speed = (t.mLocalVel.x ** 2 + t.mLocalVel.y ** 2 + t.mLocalVel.z ** 2) ** 0.5 if mine else 0.0
        return Presence(now, True, alive, mine and bool(si.mInRealtime) and v.mControl == _LOCAL_PLAYER,
                        bool(v.mInPits) if mine else False, speed, si.mSession >= _RACE)
