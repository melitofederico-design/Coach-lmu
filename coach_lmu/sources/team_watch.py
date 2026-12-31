"""The team's car seen from this PC once a second, also while somebody else drives it. Read-only (ADR-0033).

Never reads who is driving: the game's driver names are not used.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Callable

from coach_lmu.sources import lmu_layout as L
from coach_lmu.sources.base import RaceFrame
from coach_lmu.sources.lmu_native import _default_view_opener, race_from
from coach_lmu.sources.lmu_reader import LayoutMismatch, LmuReader

_LOCAL_PLAYER = 0                      # mControl


@dataclass(frozen=True)
class TeamView:
    """``frame`` has the team's car as the player; its fuel and energy are as published, 0 when they are not."""
    frame: RaceFrame | None = None
    cars: tuple[str, ...] = ()         # names of the cars in the session, to choose from
    car: str = ""                      # the one followed
    driving: bool = False              # by the person at this PC
    speed: float = 0.0
    water: float = 0.0
    compound: str = ""


class TeamWatch:
    def __init__(self, open_view: Callable = _default_view_opener) -> None:
        self._open_view = open_view
        self.wanted = ""                                     # chosen by hand; "": found alone
        self._mine = ""                                      # the car last driven from this PC

    def read(self) -> TeamView:
        try:
            view = self._open_view()
        except OSError:
            return TeamView()
        try:
            return self._read(LmuReader(view))
        except (LayoutMismatch, OSError):
            return TeamView()
        finally:
            view.close()

    def _read(self, reader: LmuReader) -> TeamView:
        snap, rows = reader.snapshot(), reader.field()
        if snap is None or not rows:
            return TeamView()
        si, name = snap.scoring_info, lambda v: L.cstr(v.mVehicleName)
        own = next((v for v in rows if v.mIsPlayer), None)
        driving = bool(own is not None and snap.player_has_vehicle and snap.telem is not None and si.mInRealtime
                       and own.mControl == _LOCAL_PLAYER)
        if driving:
            self._mine = name(own)
        # watching another car could make that one "the player": the name of ours comes first
        want = self.wanted or self._mine
        me = next((v for v in rows if name(v) == want), None) if want else own
        cars = tuple(sorted({name(v) for v in rows}))
        if me is None:
            return TeamView(cars=cars)
        telem = None
        for i in range(min(snap.active_vehicles, L.MAX_MAPPED_VEHICLES)):
            row = reader.telem_row(i, me.mID)
            if row is not None:
                telem = row
                break
        t = telem if telem is not None else L.TelemInfoV01()
        f = race_from(si, t, me, rows)
        f = replace(f, cars=tuple(replace(c, player=c.car == me.mID) for c in f.cars))
        speed = next(c.speed for c in f.cars if c.player)
        return TeamView(f, cars, name(me), driving and own.mID == me.mID, speed, si.mAvgPathWetness, L.cstr(t.mFrontTireCompoundName))
