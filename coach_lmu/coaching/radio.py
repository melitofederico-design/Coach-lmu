"""The engineer on the radio while a trial is under way (ADR-0023). Pure.

Short sentences, only on a straight, only when they are needed: silence means that it is going well.
What a lap is worth comes from the analysis that runs after every lap; what happened in the corner of the trial comes
from the live tracker, so it can be said on the next straight.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from coach_lmu.coaching import engineer_it as T
from coach_lmu.core.engineer import CONSISTENCY, MISTAKES
from coach_lmu.core.live import CornerResult, HudState, LiveReference
from coach_lmu.sources.base import RaceFrame


@dataclass(frozen=True)
class TrialStatus:
    """What the analysis knows after a lap."""

    trial: dict                        # the row of the diary
    laps: int                          # good laps since the trial started, earlier sessions included
    lap: int = -1                      # the last lap completed
    lost: bool = False                 # it cannot be used, and not because of the pits
    warm_left: int = 0                 # laps after ``lap`` that do not count yet: tyres
    track_changed: bool = False        # compared with the laps the trial started from


def attempt(trial: dict, r: CornerResult, limit_m: float, done_share: float) -> bool | None:
    """Was the change done in this corner? None: it cannot be told live."""
    if trial["kind"] == CONSISTENCY:
        return None if r.brake_diff_m is None else abs(r.brake_diff_m) <= limit_m
    if trial["metric"] not in ("brake_point", "vmin_kmh", "throttle_on", "brake_peak"):
        return None
    now = getattr(r, trial["metric"])
    return None if now is None else (now - trial["current"]) * trial["direction"] >= done_share * trial["step"]


class Radio:
    def __init__(self, cfg: dict) -> None:
        self.r, self.e = cfg["radio"], cfg["engineer"]
        self.limit_m, self.mistake_s = cfg["coaching"]["inconsistent_brake_std_m"], cfg["causes"]["mistake_s"]
        self.ref: LiveReference | None = None
        self.windows: list[tuple[float, float]] = []     # the straights, set by the live coach
        self.chars_per_s = cfg["hud"]["voice_chars_per_s"]
        self.near = False                                # another car close by
        self._clear()

    def _clear(self) -> None:
        self.status: TrialStatus | None = None
        self.done: bool | None = None                    # the last attempt
        self.reminded_lap: int | None = None
        self.bad = 0                                     # attempts in a row that went wrong
        self.first_lap: int | None = None                # leaving the pits, cold tyres: not judged
        self.stopped = False                             # sent back to the old way
        self.finished = False
        self.suspended = False
        self._entry: tuple[int, float | None, bool] | None = None      # lap, delta and validity where the corner starts
        self.queue: list[tuple[str, int]] = []           # (sentence, last lap in which it still makes sense)

    @property
    def active(self) -> bool:
        return self.status is not None

    # -- after every lap -----------------------------------------------------------
    def set_status(self, status: TrialStatus | None, ref: LiveReference | None) -> None:
        key = self.ref.key_id if self.ref is not None else None
        self.ref = ref
        if status is None:
            if self.active and not self.suspended and ref is not None and ref.key_id != key:
                self._clear()                            # rain or other tyres: that trial cannot go on here
                self.queue = [(T.RADIO_TRACK, 1 << 30)]
            else:
                self._clear()
            return
        old = self.status
        if old is None or old.trial["id"] != status.trial["id"]:
            self._clear()
            old = None
            self.finished = status.laps >= self.e["min_laps"]            # nothing new to announce
        self.status = status
        until = status.lap + 2
        if status.track_changed != self.suspended:
            self.suspended = status.track_changed
            if self.suspended:
                self.queue = [(T.RADIO_TRACK, until)]
                return
        if self.suspended or old is None or status.lap == old.lap:
            return
        need = self.e["min_laps"]
        if status.lost:
            self.queue.append((T.RADIO_LOST, until))
        elif status.laps >= need and not self.finished:
            self.finished = True
            self.queue = [(T.radio_end(status.laps), 1 << 30)]
        elif status.laps > old.laps and need - status.laps == self.r["laps_left_to_say"]:
            self.queue.append((T.radio_progress(status.laps, need - status.laps), until))

    # -- while driving -------------------------------------------------------------
    def on_race(self, f: RaceFrame) -> None:
        me = next((c for c in f.cars if c.player), None)
        self.near = me is not None and any(not c.player and not c.in_pits and abs(c.ahead_m) <= self.r["near_ahead_m"]
                                           and abs(c.left_m) <= self.r["near_side_m"] for c in f.cars)

    def _warm(self, lap: int) -> bool:
        return lap - self.status.lap <= self.status.warm_left

    def _corner(self):
        if self.ref is None or self.status is None:
            return None
        return next((c for c in self.ref.corners if c.number == self.status.trial["corner"]), None)

    def on_state(self, state: HudState, results: list[CornerResult]) -> None:
        if self.first_lap is None:
            self.first_lap = state.lap
        self.queue = [q for q in self.queue if state.lap <= q[1]]
        c = self._corner()
        if c is None or self.suspended or self.stopped or self.finished:
            return
        if c.seg_start <= state.d < c.exit_d and (self._entry is None or self._entry[0] != state.lap):
            self._entry = (state.lap, state.delta, state.invalid)
        r = next((r for r in results if r.corner == c.number), None)
        if r is None:
            return
        trial = self.status.trial
        ok = attempt(trial, r, self.limit_m, self.e["done_share"])
        if state.lap == self.first_lap or self._warm(state.lap):
            self.done = None if ok is None else False
            return
        lost = wide = False
        if self._entry is not None and self._entry[0] == state.lap:
            _, delta, invalid = self._entry
            wide = state.invalid and not invalid
            lost = delta is not None and state.delta is not None and state.delta - delta >= self.mistake_s
        wrong = wide or lost
        self.bad = self.bad + 1 if wrong and ok is not False else 0      # an error without the change says nothing about it
        self.queue = [q for q in self.queue if q[0] != T.radio_good(c.name)]             # that was the attempt before
        if self.bad >= self.r["mistakes_to_stop"] and trial["kind"] not in (CONSISTENCY, MISTAKES):
            self.stopped = True
            self.queue = [(T.radio_back(trial), state.lap + 1)]
            return
        if ok and not wrong and self.done is not True:                   # said when it starts to work, not every lap
            self.queue.append((T.radio_good(c.name), state.lap + 1))
        self.done = None if ok is None else ok and not wrong

    def candidates(self, state: HudState) -> list[tuple[str, str]]:
        """(sentence, kind) that make sense now, the most urgent first; the caller checks the straight."""
        if self.near or state.speed_kmh < self.r["min_speed_kmh"]:
            return []
        out = [(text, "status") for text, _ in self.queue]
        c = self._corner()
        if c is None or self.suspended or self.stopped or self.finished or self.done is True:
            return out
        if self.done is None and self.reminded_lap is not None:          # cannot be told live: once is enough
            return out
        if self.reminded_lap is not None and state.lap - self.reminded_lap < self.r["repeat_laps"]:
            return out
        if self._warm(state.lap + (state.d > c.target_d)):                # the next time through the corner
            return out
        text = T.radio_reminder(self.status.trial, c.name)
        a, b = self._straight(text, c.target_d)
        if a <= state.d <= b or a <= state.d + self.ref.length <= b:
            out.append((text, "reminder"))
        return out

    def _straight(self, text: str, corner_d: float) -> tuple[float, float]:
        """The last straight before the corner that is long enough for the sentence; the longest one if none is."""
        ref, need = self.ref, len(text) / self.chars_per_s + self.r["straight_margin_s"]
        at = lambda d: float(np.interp(d % ref.length, ref.d, ref.t)) + ref.lap_time * (d // ref.length)
        found = [((corner_d - b) % ref.length, at(b) - at(a), (a, b)) for a, b in self.windows]
        fits = [f for f in found if f[1] >= need]
        if fits:
            return min(fits)[2]
        return max(found, key=lambda f: f[1])[2] if found else (1.0, 0.0)

    def said(self, text: str, kind: str, state: HudState) -> None:
        if kind == "reminder":
            self.reminded_lap = state.lap
        else:
            self.queue = [q for q in self.queue if q[0] != text]
