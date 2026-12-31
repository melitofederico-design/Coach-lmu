"""What the coach says while driving, and when (brief §4/§5). Pure.

- Long (spoken) messages only inside the straight windows of ``live_rules``
  and only if they end before the next braking zone.
- Before a corner: its advice (only the top-priority ones), at most every
  ``voice_repeat_laps`` laps; on the straight before it, or the one before
  that if the sentence does not fit.
- After a corner where you hit the target of an advice you have heard: a short praise, when it starts to work and not
  every lap.
- Short cue (two or three words, optional): on the laps when the full advice of a corner
  is not spoken, just before its braking zone and never while cornering or braking.
- While a trial of the engineer is under way (``radio``) the advice is silent: one thing at a time.
- After a corner with an advice whose target was missed (optional): by how much, about that thing only. Not after a big
  mistake, which is not a habit, and not while the tyres are still cold.
- ``sentences`` off: no full advice, only the short words before the corner.
- Audio-only mode (VR): the post-corner outcome is spoken at the next window.
"""

from __future__ import annotations

from dataclasses import dataclass

from coach_lmu.coaching import messages_it as M
from coach_lmu.coaching.kinds import FOCUS_KINDS, AdviceKind as K
from coach_lmu.coaching.radio import Radio
from coach_lmu.coaching.live_rules import can_deliver, message_windows
from coach_lmu.core.live import CornerResult, HudState, LiveReference


@dataclass(frozen=True)
class LiveAdvice:
    corner: int
    name: str
    kind: K
    short: str
    target: float | None
    priority: float


@dataclass(frozen=True)
class Say:
    text: str
    reason: str          # "advice" | "praise" | "outcome" | "cue" | "after" | "radio"
    corner: int


def live_advice(history: list[dict], names: dict[int, str], top_n: int) -> list[LiveAdvice]:
    """From stored/fresh advice dicts (``Coaching.history()`` or ``Database.previous_advice``)."""
    ranked = sorted(history, key=lambda a: (-(a.get("priority") or 0.0), a["corner"]))[:top_n]
    return [LiveAdvice(a["corner"], names.get(a["corner"], f"Curva {a['corner']}"), K(a["kind"]),
                       a.get("short") or a.get("text", ""), a.get("target"), a.get("priority") or 0.0)
            for a in ranked if a["corner"] in names]


def focus_history(history: list[dict], focus: str) -> tuple[list[dict], bool]:
    """Only the advice about the chosen theme; everything (and False) when there is none about it."""
    themes = [f for f in focus.split(",") if f in FOCUS_KINDS]          # more than one: "braking,exit"
    if not themes:
        return history, True
    wanted = {k.value for f in themes for k in FOCUS_KINDS[f]}
    chosen = [a for a in history if a["kind"] in wanted]
    return (chosen, True) if chosen or not history else (history, False)


def target_met(a: LiveAdvice, r: CornerResult) -> bool:
    if a.target is None:
        return False
    if a.kind is K.BRAKE_LATER:
        return r.brake_point is not None and r.brake_point >= a.target - 1.0
    if a.kind is K.BRAKE_EARLIER:
        return r.brake_point is not None and r.brake_point <= a.target + 1.0
    if a.kind is K.BRAKE_CONSISTENCY:
        return r.brake_diff_m is not None and abs(r.brake_diff_m) <= 4.0
    if a.kind is K.BRAKE_PRESSURE:
        return r.brake_peak is not None and r.brake_peak >= a.target - 0.03
    if a.kind is K.VMIN:
        return r.vmin_kmh >= a.target - 1.0
    if a.kind is K.THROTTLE_ON:
        return r.throttle_on is not None and r.throttle_on <= a.target + 2.0
    return False


class LiveCoach:
    def __init__(self, coach_cfg: dict, hud_cfg: dict, audio_only: bool = False,
                 cues: bool = False, radio: Radio | None = None, after: bool = False, sentences: bool = True,
                 warm_laps: int = 0) -> None:
        self.radio = radio
        self.ccfg, self.hud = coach_cfg, hud_cfg
        self.cues, self.after, self.sentences = cues, after, sentences
        self.warm_laps = warm_laps
        self.cued: tuple[int, int] | None = None          # (lap, corner) of the last cue
        self.audio_only = audio_only
        self.ref: LiveReference | None = None
        self.advice: dict[int, LiveAdvice] = {}
        self.windows: list[tuple[float, float]] = []
        self.pending: list[Say] = []
        self.wall: list[str] = []                         # from the pit wall: first of all, and only for this lap
        self.busy_until = -1e9
        self.last_spoken_lap: dict[int, int] = {}
        self.told: set[tuple[int, K]] = set()             # asked or commented: only then a praise makes sense
        self.works: dict[tuple[int, K], bool] = {}        # how the last attempt went
        self.commented: dict[int, int] = {}               # corner -> lap of the last comment

    def set_reference(self, ref: LiveReference | None, advice: list[LiveAdvice]) -> None:
        self.ref = ref
        self.advice = {a.corner: a for a in advice}
        self.windows = []
        if ref is not None:
            zones = sorted((c.target_d - self.ccfg["message_gap_before_brake_m"],
                            c.exit_d + self.ccfg["message_gap_after_exit_m"]) for c in ref.corners)
            merged: list[list[float]] = []
            for a, b in zones:
                if merged and a <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], b)
                else:
                    merged.append([a, b])
            self.windows = message_windows([(a, b) for a, b in merged], ref.length)
        if self.radio is not None:
            self.radio.windows = self.windows

    def _metres(self, text: str, speed_ms: float) -> float:
        return len(text) / self.hud["voice_chars_per_s"] * max(speed_ms, 1.0)

    def update(self, state: HudState, events: list) -> list[Say]:
        if self.radio is not None:
            self.radio.on_state(state, [e for e in events if isinstance(e, CornerResult)])
        for e in events:
            if isinstance(e, CornerResult):
                a = self.advice.get(e.corner)
                if a is not None:
                    met, key = target_met(a, e), (a.corner, a.kind)
                    starts = met and key in self.told and not self.works.get(key, False)
                    self.works[key] = met
                    if met:
                        self.pending = [p for p in self.pending if p.corner != e.corner]
                    if starts:
                        self.pending.append(Say(M.live_praise(e.name), "praise", e.corner))
                        continue
                text = self._after(a, e, state) if a is not None and self.after else None
                if text is not None:                      # only the latest: an older one is no longer about now
                    self.pending = [p for p in self.pending if p.reason != "after"]
                    self.pending.append(Say(text, "after", e.corner))
                elif self.audio_only:
                    self.pending.append(Say(M.flash_speech(e.name, e.brake_diff_m, e.vmin_diff_kmh),
                                            "outcome", e.corner))
        self.pending = self.pending[-3:]                  # never a backlog of stale messages
        wall = self._wall(state)
        if wall is not None:
            return [wall]
        if self.ref is None or state.game_t < self.busy_until:
            return []
        v = state.speed_kmh / 3.6
        L = self.ref.length
        for text, kind in self.radio.candidates(state) if self.radio is not None else ():
            if state.brake <= 0.05 and can_deliver(state.d, self._metres(text, v), self.windows, L):
                self.radio.said(text, kind, state)
                self.busy_until = state.game_t + len(text) / self.hud["voice_chars_per_s"]
                return [Say(text, "radio", 0)]
        candidates = list(self.pending)
        # advice for the next corner, or the one after it when the straight right before
        # that corner is too short for the sentence (the corner is named, so it stays clear)
        corners = self.ref.corners
        i = next((k for k, c in enumerate(corners) if c.name == state.next_corner), None)
        if i is not None:
            for c in (corners[i], corners[(i + 1) % len(corners)]):
                if c.number not in self.advice or not self.sentences:
                    continue
                last = self.last_spoken_lap.get(c.number)
                if last is None or state.lap - last >= self.hud["voice_repeat_laps"]:
                    candidates.append(Say(M.speakable(self.advice[c.number].short), "advice", c.number))
        for say in candidates:
            if can_deliver(state.d, self._metres(say.text, v), self.windows, L):
                if say in self.pending:
                    self.pending.remove(say)
                if say.reason == "advice":
                    self.last_spoken_lap[say.corner] = state.lap
                    self.told.add((say.corner, self.advice[say.corner].kind))
                elif say.reason == "after" and say.corner in self.advice:     # said, not only prepared
                    self.commented[say.corner] = state.lap
                    self.told.add((say.corner, self.advice[say.corner].kind))
                self.busy_until = state.game_t + len(say.text) / self.hud["voice_chars_per_s"]
                return [say]
        cue = self._cue(state, corners[i] if i is not None else None, i, v)
        return [cue] if cue is not None else []

    def _after(self, a: LiveAdvice, r: CornerResult, state: HudState) -> str | None:
        laps = state.laps
        if next((i for i, row in enumerate(laps) if row.pit), len(laps)) < self.warm_laps:
            return None                                  # cold tyres: braking early is right
        if target_met(a, r) or state.lap - self.commented.get(r.corner, -99) < self.ccfg["after_repeat_laps"]:
            return None
        if state.invalid or abs(r.brake_diff_m or 0.0) > self.ccfg["after_mistake_brake_m"] or abs(
                r.vmin_diff_kmh) > self.ccfg["after_mistake_vmin_kmh"]:
            return None
        return M.after_corner(a.kind, r.name, a.target, r.brake_point, r.brake_diff_m, r.brake_peak, r.vmin_kmh, r.throttle_on,
                              self.ccfg["after_min_miss"])

    def _wall(self, state: HudState) -> Say | None:
        """A stop must be known also without a reference: then at full throttle, which is not a corner."""
        if not self.wall or state.game_t < self.busy_until or state.brake > 0.05:
            return None
        text, v = self.wall[0], state.speed_kmh / 3.6
        if self.ref is None or not self.windows:
            if state.throttle < 0.95 or state.speed_kmh < self.hud["wall_min_speed_kmh"]:
                return None
        elif not can_deliver(state.d, self._metres(text, v), self.windows, self.ref.length):
            return None
        self.wall.pop(0)
        self.busy_until = state.game_t + len(text) / self.hud["voice_chars_per_s"]
        return Say(text, "wall", 0)

    def _cue(self, state: HudState, c, i: int | None, v: float) -> Say | None:
        if not self.cues or c is None or c.number not in self.advice or c.brake_point is None:
            return None
        heard = self.last_spoken_lap.get(c.number)
        if self.cued == (state.lap, c.number) or self.sentences and heard in (None, state.lap):
            return None                                  # said this lap, or the full advice was never heard
        if state.brake > 0.05 or v < 5.0:
            return None
        prev = self.ref.corners[i - 1]
        if i > 0 and state.d < prev.exit_d:
            return None                                  # still in the previous corner
        text = M.cue(self.advice[c.number].kind)
        duration = len(text) / self.hud["voice_chars_per_s"]
        left = (c.brake_point - state.d) / v - self.hud["reaction_time_s"]
        if not duration + self.hud["cue_gap_s"] <= left <= self.hud["cue_max_ahead_s"]:
            return None
        self.cued = (state.lap, c.number)
        self.told.add((c.number, self.advice[c.number].kind))
        self.busy_until = state.game_t + duration
        return Say(text, "cue", c.number)
