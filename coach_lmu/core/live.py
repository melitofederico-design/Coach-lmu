"""Live tracking against the reference (brief §5). Pure: no Qt, no I/O, O(1) per sample.

Per telemetry sample:
- lap distance: dead reckoning (speed x dt), re-anchored on scoring ``lap_dist``
  and, when a reference exists, snapped by projecting the car position on
  the reference line within ``projection_window_m`` (ADR-0004);
- live delta vs the reference, next corner, countdown to the reference
  braking point, beep trigger anticipated by the reaction time;
- after each corner: braking point, peak, Vmin, throttle compared with the
  reference -> a coloured flash.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from coach_lmu.core.corners import CornerDef
from coach_lmu.core.lapbook import LapBook, LapRow
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.metrics import CornerMetrics
from coach_lmu.sources.base import ScoringSample, SessionInfo, TelemetrySample


# --------------------------------------------------------------------------- reference


@dataclass(frozen=True)
class LiveCorner:
    number: int
    name: str
    brake_point: float | None      # reference braking point (m)
    apex: float
    vmin_kmh: float
    min_gear: int | None
    seg_start: float
    seg_end: float
    exit_d: float                  # where the post-corner flash is shown
    throttle_on: float | None = None    # back to the throttle, for its beep
    loss: float | None = None      # mean time lost here against the reference (s)

    @property
    def target_d(self) -> float:
        """Countdown target: the braking point, or the apex for corners taken without braking."""
        return self.brake_point if self.brake_point is not None else self.apex


@dataclass
class LiveReference:
    key_id: str
    label: str
    lap_time: float
    d: np.ndarray
    t: np.ndarray
    x: np.ndarray
    z: np.ndarray
    corners: list[LiveCorner]
    throttle: np.ndarray | None = None
    brake: np.ndarray | None = None
    track: str = ""                # id of the corner map, for the corners chosen by the driver

    @property
    def length(self) -> float:
        return float(self.d[-1])

    @staticmethod
    def build(key_id: str, trace: LapTrace, corners: list[CornerDef], metrics: list[CornerMetrics],
              exit_distance_m: float,
              targets: list[tuple[float | None, float | None]] | None = None,
              gas: list[float | None] | None = None, losses: list[float | None] | None = None,
              track: str = "") -> "LiveReference":
        """``targets``: braking point and Vmin to aim at now, when the trace is another driver's lap;
        ``gas``: the same for the return to the throttle."""
        live = []
        for i, (c, m) in enumerate(zip(corners, metrics)):
            brake, vmin = targets[i] if targets is not None else (m.brake_point, m.vmin_kmh)
            apex = m.apex if m.apex is not None else c.apex_d
            exit_d = max(m.full_throttle or 0.0, apex + exit_distance_m)
            on = m.throttle_on if gas is None else gas[i]
            if on is not None and brake is not None and on <= brake:
                on = None
            live.append(LiveCorner(c.number, c.name, brake, apex, vmin or 0.0, m.min_gear,
                                   c.seg_start, c.seg_end, min(exit_d, c.seg_end), on, losses[i] if losses else None))
        return LiveReference(key_id, trace.label, trace.lap_time, trace.d.copy(), trace.t.copy(),
                             trace.x.copy(), trace.z.copy(), live, trace.throttle.copy(), trace.brake.copy(), track)


# --------------------------------------------------------------------------- outputs


@dataclass(frozen=True)
class Flash:
    corner: int
    text: str
    color: str                     # "green" | "yellow" | "red"
    until_t: float                 # game time


@dataclass(frozen=True)
class HudState:
    host_ns: int                   # when the source read the sample (latency)
    game_t: float
    lap: int
    d: float
    speed_kmh: float
    delta: float | None            # s vs reference (+ = slower)
    next_corner: str | None
    to_brake_m: float | None       # distance to the reference braking point
    countdown: float | None        # 1 -> 0 inside the countdown range, else None
    target_vmin_kmh: float | None
    target_gear: int | None
    flash: Flash | None
    has_reference: bool
    count: int | None = None       # 3, 2, 1, then 0 = "FRENA", in time with the beep; else None
    throttle: float = 0.0
    brake: float = 0.0
    ref_throttle: float | None = None   # the reference pedals at this point of the lap
    ref_brake: float | None = None
    invalid: bool = False                # the car went wide: the game is judging the lap, or has cancelled it
    gear: int = 0
    laps: tuple[LapRow, ...] = ()        # the last ones, newest first
    best_lap: float | None = None
    sector: int | None = None            # 0, 1, 2
    sectors: tuple[float | None, ...] = (None, None, None)     # s vs reference; after ``sector``: last lap's


@dataclass(frozen=True)
class Beep:
    corner: int
    d: float                       # live distance when it fired
    trigger_d: float               # the point minus the reaction distance
    host_ns: int
    kind: str = "brake"            # "brake" | "gas"


@dataclass(frozen=True)
class CornerResult:
    corner: int
    name: str
    lap: int
    brake_point: float | None
    brake_peak: float | None
    vmin_kmh: float
    throttle_on: float | None
    brake_diff_m: float | None     # live - reference (+ = later)
    vmin_diff_kmh: float
    color: str
    text: str


@dataclass(frozen=True)
class LapDone:
    lap: int
    game_t: float


# --------------------------------------------------------------------------- tracker


class _Sustained:
    """First crossing of a threshold that is held for a minimum time."""

    def __init__(self, threshold: float, min_s: float, above: bool = True) -> None:
        self.threshold, self.min_s, self.above = threshold, min_s, above
        self.reset()

    def reset(self) -> None:
        self.candidate: tuple[float, float] | None = None     # (d, t)
        self.confirmed: float | None = None

    def update(self, value: float, d: float, t: float, prev_value: float, prev_d: float) -> None:
        if self.confirmed is not None:
            return
        on = value > self.threshold if self.above else value < self.threshold
        if not on:
            self.candidate = None
            return
        if self.candidate is None:
            was = prev_value > self.threshold if self.above else prev_value < self.threshold
            if not was and value != prev_value:
                frac = (self.threshold - prev_value) / (value - prev_value)
                cd = prev_d + min(max(frac, 0.0), 1.0) * (d - prev_d)
            else:
                cd = d
            self.candidate = (cd, t)
        elif t - self.candidate[1] >= self.min_s:
            self.confirmed = self.candidate[0]


@dataclass
class _CornerLive:
    brake: _Sustained
    release: _Sustained
    throttle: _Sustained
    peak: float = 0.0
    vmin: float = math.inf
    beeped: bool = False
    gas_beeped: bool = False
    done: bool = False


def ref_corners(ref: LiveReference | None) -> list[LiveCorner]:
    return ref.corners if ref is not None else []


class LiveTracker:
    def __init__(self, hud_cfg: dict, metrics_cfg: dict, reference: LiveReference | None = None) -> None:
        self.hud = hud_cfg
        self.mcfg = metrics_cfg
        self.ref: LiveReference | None = None
        self.track_length = 0.0
        self.lap = -1
        self.d = 0.0
        self.prev_d = 0.0
        self.prev_t: float | None = None
        self.lap_t0 = 0.0
        self.prev_brake = 0.0
        self.prev_throttle = 0.0
        self.flash: Flash | None = None
        self._go_until = -1.0                  # game time until which "FRENA" stays on
        self._corners: list[_CornerLive] = []
        self._scoring: ScoringSample | None = None
        self._flag_wide = False                # the game is judging, or has cancelled, this lap: the car went wide
        self._far = 0                          # scoring rows in a row that contradict the live distance
        self._max_d = 0.0                      # farthest point of this lap
        self.beep_kinds = frozenset({"brake"})  # what beeps ...
        self.beep_where = "all"                # ... and where: "all", "worst" or "custom"
        self.beep_custom: dict[str, list[int]] = {}     # track -> corner numbers
        self._loud: tuple | None = None        # (what it was made from, the corners that beep)
        self.book = LapBook(hud_cfg["lap_history"])
        self.sure = False                      # near the reference line and in agreement with the game
        self.set_reference(reference)

    # -- inputs --------------------------------------------------------------
    def set_reference(self, ref: LiveReference | None) -> None:
        """Swap the reference (between samples). If the corners are the same ones (same numbers),
        the state of the current lap is kept, so a corner being driven is not measured twice."""
        old = [c.number for c in self.ref.corners] if self.ref is not None else None
        self.ref, self._loud = ref, None
        if ref is not None:
            self.track_length = ref.length
        if ref is None or old != [c.number for c in ref.corners]:
            self._reset_corners()

    def on_session(self, info: SessionInfo) -> None:
        self.track_length = info.track_length or self.track_length
        self.lap = -1
        self.prev_t = None
        self._scoring = None
        self._flag_wide, self._far, self.sure = False, 0, False
        self.flash = None
        self._go_until = -1.0
        self.book.reset()

    def on_scoring(self, s: ScoringSample) -> None:
        self._flag_wide = s.count_lap_flag != 2 and not s.in_pits
        if s.track_length > 0 and self.ref is None:
            self.track_length = s.track_length
        self._scoring = s
        self.book.on_scoring(s)

    def _reset_corners(self) -> None:
        m = self.mcfg
        self._corners = [_CornerLive(_Sustained(m["brake_on_threshold"], m["brake_on_min_duration_s"]),
                                     _Sustained(m["brake_on_threshold"], m["brake_on_min_duration_s"], above=False),
                                     _Sustained(m["throttle_on_threshold"], m["throttle_on_min_duration_s"]))
                         for _ in (self.ref.corners if self.ref else [])]

    # -- distance ------------------------------------------------------------
    def _project(self, x: float, z: float, d_guess: float) -> float | None:
        ref = self.ref
        w = self.hud["projection_window_m"]
        n = len(ref.d)
        step = ref.d[1] - ref.d[0]
        i0 = max(0, int((d_guess - w) / step))
        i1 = min(n - 1, int((d_guess + w) / step) + 1)
        if i1 <= i0:
            return None
        dx = ref.x[i0:i1 + 1] - x
        dz = ref.z[i0:i1 + 1] - z
        dist2 = dx * dx + dz * dz
        k = int(np.argmin(dist2))
        if dist2[k] > self.hud["projection_max_lateral_m"] ** 2:
            return None
        i = i0 + k
        best_d = float(ref.d[i])
        for a, b in ((i - 1, i), (i, i + 1)):
            if a < 0 or b >= n:
                continue
            sx, sz = ref.x[b] - ref.x[a], ref.z[b] - ref.z[a]
            seg2 = sx * sx + sz * sz
            if seg2 <= 0:
                continue
            u = ((x - ref.x[a]) * sx + (z - ref.z[a]) * sz) / seg2
            if 0.0 <= u <= 1.0:
                best_d = float(ref.d[a] + u * (ref.d[b] - ref.d[a]))
                break
        return best_d

    def _distance(self, s: TelemetrySample, new_lap: bool) -> float:
        v = s.speed
        if new_lap or self.prev_t is None:
            d = 0.0
            self._far = 0
        else:
            d = self.d + v * max(0.0, s.elapsed_time - self.prev_t)
        sc, floor = self._scoring, self.d - 0.5
        if sc is not None and abs(sc.current_et - s.elapsed_time) < 0.5:
            anchored = sc.lap_dist + v * (s.elapsed_time - sc.current_et)
            gap = abs(anchored - d)
            if not new_lap and (self.track_length <= 0 or gap < self.track_length / 2):     # beyond: a row across the line
                # after an off the car can be far from where its speed says, also behind: the game knows
                self._far = self._far + 1 if gap >= self.hud["position_doubt_m"] else 0
                if self._far != 1:                                                         # one row alone can be stale
                    d, self._far = anchored, 0
                    floor = min(floor, d)
            self._scoring = None
        if self.ref is not None:
            p = self._project(s.pos_x, s.pos_z, d)
            self.sure = p is not None and self._far == 0
            if p is not None:
                d = p
        if not new_lap:
            d = max(d, floor)                   # backwards only when the game says so
        return d

    # -- per sample ----------------------------------------------------------
    def on_sample(self, s: TelemetrySample) -> tuple[HudState, list]:
        events: list = []
        new_lap = s.lap_number != self.lap
        if new_lap:
            if self.lap >= 0:
                events.append(LapDone(self.lap, s.elapsed_time))
            self.lap = s.lap_number
            self._reset_corners()
        before = self.d
        self.d = self._distance(s, new_lap)
        jumped = not new_lap and abs(self.d - before) > self.hud["position_doubt_m"]
        self.prev_d = 0.0 if new_lap else self.d if jumped else before       # nothing was driven through in a jump
        if new_lap or self.d > self._max_d:
            self._max_d = self.d
        elif self.d < self._max_d - self.hud["position_doubt_m"]:             # it went back: those corners come again
            self._max_d = self.d
            for c, st in zip(ref_corners(self.ref), self._corners):
                if c.brake_point is not None and c.brake_point > self.d:
                    st.beeped = False
                if c.throttle_on is not None and c.throttle_on > self.d:
                    st.gas_beeped = False
        v = s.speed
        if new_lap:
            self.lap_t0 = s.elapsed_time - self.d / max(v, 1.0)
        t = s.elapsed_time
        ref = self.ref
        delta = None
        next_name = to_brake = countdown = vmin_t = None
        gear_t = count = ref_thr = ref_brk = None
        if ref is not None:
            if self.sure and 0.0 <= self.d <= ref.length:
                delta = (t - self.lap_t0) - float(np.interp(self.d, ref.d, ref.t))
            events += self._corners_update(s)      # it also lights "FRENA"
            nxt = self._next_corner()
            if nxt is not None:
                corner, dist = nxt
                next_name, to_brake = corner.name, dist
                vmin_t, gear_t = corner.vmin_kmh, corner.min_gear
                start = self.hud["countdown_start_m"]
                if dist <= start:
                    countdown = max(0.0, dist / start)
                count = self._count(corner, dist, v) if self.sure else None
            if ref.throttle is not None and ref.brake is not None:
                ref_thr = float(np.interp(self.d, ref.d, ref.throttle))
                ref_brk = float(np.interp(self.d, ref.d, ref.brake))
            if t < self._go_until:
                count = 0
        if self.flash is not None and t > self.flash.until_t:
            self.flash = None
        invalid = s.lap_invalidated or self._flag_wide
        self.book.on_sample(t, self.lap, s.current_sector, delta, invalid, ref)
        self.prev_t = t
        self.prev_brake, self.prev_throttle = s.brake, s.throttle
        state = HudState(s.host_ns, t, self.lap, self.d, v * 3.6, delta, next_name, to_brake, countdown,
                         vmin_t, gear_t, self.flash, ref is not None, count, s.throttle, s.brake, ref_thr, ref_brk,
                         invalid, s.gear, self.book.laps, self.book.best, self.book.sector, self.book.sectors)
        return state, events

    def _count(self, corner: LiveCorner, dist: float, v: float) -> int | None:
        """3, 2, 1 in equal time steps that end exactly when the braking beep fires."""
        if corner.brake_point is None or v < 1.0:
            return None
        left = dist / v - self.hud["reaction_time_s"]
        if left <= 0.0:
            return None
        n = math.ceil(left / self.hud["count_step_s"])
        return n if n <= 3 else None

    def _next_corner(self) -> tuple[LiveCorner, float] | None:
        corners = self.ref.corners
        if not corners:
            return None
        for c, st in zip(corners, self._corners):
            if not st.done and c.target_d >= self.d - 1.0:
                return c, max(0.0, c.target_d - self.d)
        first = corners[0]
        return first, self.ref.length - self.d + first.target_d

    def _beeps_at(self, corner: LiveCorner, kind: str) -> bool:
        return kind in self.beep_kinds and corner.number in self._loud_corners()

    def _loud_corners(self) -> frozenset[int]:
        """Every corner until there is something to choose from: a missing beep would be a surprise."""
        ref, chosen = self.ref, self.beep_custom.get(self.ref.track)
        made_from = (self.beep_where, tuple(chosen or ()))
        if self._loud is None or self._loud[0] != made_from:
            numbers = [c.number for c in ref.corners]
            if self.beep_where == "worst":
                slow = sorted((c for c in ref.corners if (c.loss or 0.0) > 0.0), key=lambda c: -c.loss)
                numbers = [c.number for c in slow[:self.hud["beep_worst_corners"]]] or numbers
            elif self.beep_where == "custom":
                numbers = [n for n in numbers if n in (chosen or ())] or numbers
            self._loud = (made_from, frozenset(numbers))
        return self._loud[1]

    def _corners_update(self, s: TelemetrySample) -> list:
        events = []
        d, prev_d, t = self.d, self.prev_d, s.elapsed_time
        reaction = self.hud["reaction_time_s"] * s.speed
        for c, st in zip(self.ref.corners, self._corners):
            if st.done:
                continue
            if c.brake_point is not None and not st.beeped:
                trigger = c.brake_point - reaction
                if prev_d < trigger <= d:
                    st.beeped = True
                    if self.sure:                      # better none than one in the wrong place
                        self._go_until = t + self.hud["count_go_s"]
                        if self._beeps_at(c, "brake"):
                            events.append(Beep(c.number, d, trigger, s.host_ns))
                elif d > c.brake_point:
                    st.beeped = True               # joined the lap too late for this one
            if c.throttle_on is not None and not st.gas_beeped:
                trigger = c.throttle_on - reaction
                if prev_d < trigger <= d:
                    st.gas_beeped = True
                    late = s.throttle <= self.mcfg["throttle_on_threshold"]      # already on it: nothing to say
                    if self.sure and late and self._beeps_at(c, "gas"):
                        events.append(Beep(c.number, d, trigger, s.host_ns, "gas"))
                elif d > c.throttle_on:
                    st.gas_beeped = True
            if c.seg_start <= d <= c.seg_end:
                st.brake.update(s.brake, d, t, self.prev_brake, prev_d)
                if st.brake.confirmed is not None:
                    st.release.update(s.brake, d, t, self.prev_brake, prev_d)
                    st.peak = max(st.peak, s.brake)
                if d >= c.apex - self.mcfg["apex_window_m"]:
                    st.vmin = min(st.vmin, s.speed * 3.6)
                if (st.brake.confirmed is None or st.release.confirmed is not None) and d >= c.apex - 30.0:
                    st.throttle.update(s.throttle, d, t, self.prev_throttle, prev_d)
            if prev_d < c.exit_d <= d:
                st.done = True
                events.append(self._result(c, st, t))
            elif prev_d >= c.exit_d:
                st.done = True                     # joined the lap after this corner: no result
        return events

    def _result(self, c: LiveCorner, st: _CornerLive, t: float) -> CornerResult:
        h = self.hud
        vmin = st.vmin if st.vmin < math.inf else 0.0
        vd = vmin - c.vmin_kmh
        bp = st.brake.confirmed
        bd = None if (bp is None or c.brake_point is None) else bp - c.brake_point
        early = max(0.0, -bd) if bd is not None else 0.0
        if early <= h["flash_green_brake_m"] and vd >= -h["flash_green_vmin_kmh"]:
            color = "green"
        elif early <= h["flash_yellow_brake_m"] and vd >= -h["flash_yellow_vmin_kmh"]:
            color = "yellow"
        else:
            color = "red"
        parts = []
        if bd is not None:
            if abs(bd) < 1.0:
                parts.append("Staccata = rif.")
            else:
                parts.append(f"Staccata {abs(bd):.0f} m {'prima' if bd < 0 else 'dopo'}")
        elif c.brake_point is not None:
            parts.append("Senza staccata")
        if round(abs(vd)) == 0:
            parts.append("Vmin = rif.")
        else:
            parts.append(f"Vmin {'+' if vd > 0 else '−'}{abs(vd):.0f} km/h")
        text = " · ".join(parts)
        self.flash = Flash(c.number, text, color, t + h["flash_duration_s"])
        return CornerResult(c.number, c.name, self.lap, bp, st.peak if bp is not None else None, vmin,
                            st.throttle.confirmed, bd, vd, color, text)
