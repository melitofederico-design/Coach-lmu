"""SyntheticSource: a generated closed track and laps with known ground truth.

The generator is the QA oracle (brief §7): it knows, for every lap and every
corner, the true braking point, apex position, minimum speed and throttle
pick-up point, and exposes them in ``SyntheticSource.truth`` so tests can
check that the analysis recovers them.

Synthetic frame convention (documented, not the game's): the car moves along
local +z, so ``vel_z`` = speed, ``accel_z`` = longitudinal acceleration
(negative when braking), ``accel_x`` = lateral acceleration (positive in a
right-hand corner), ``yaw_rate`` positive turning right, ``steering``
positive to the right. Downstream code must not rely on raw axis signs (the
LMU convention is open question Q4); it uses speed, positions and |yaw|.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from itertools import combinations
from typing import Callable, Literal

import numpy as np

from coach_lmu.sources.base import (
    Event,
    ScoringSample,
    SessionInfo,
    SourceState,
    SourceStatus,
    TelemetrySample,
    TelemetrySource,
)

KMH = 1.0 / 3.6
LapKind = Literal["out", "flying", "invalid", "spin", "in"]


# --------------------------------------------------------------------------- track


@dataclass(frozen=True)
class Straight:
    length: float


@dataclass(frozen=True)
class Corner:
    name: str
    angle_deg: float        # > 0 right-hand, < 0 left-hand
    radius: float
    vmin_kmh: float
    brake_dist: float       # nominal braking point, metres before the apex
    brake_peak: float = 0.9


@dataclass
class TrackCorner:
    index: int              # 1-based, in lap order
    name: str
    angle_deg: float
    radius: float
    start_s: float
    apex_s: float
    end_s: float
    vmin_kmh: float
    brake_dist: float
    brake_peak: float

    @property
    def direction(self) -> int:
        return 1 if self.angle_deg > 0 else -1


@dataclass
class SyntheticTrack:
    name: str
    length: float
    width: float
    corners: list[TrackCorner]
    s: np.ndarray           # 1 m grid, 0..length inclusive
    x: np.ndarray           # centreline
    z: np.ndarray
    y: np.ndarray
    heading: np.ndarray
    curvature: np.ndarray   # signed, > 0 turning right (1/m)
    closure_error: float

    def point(self, s: float) -> tuple[float, float, float, float]:
        s = s % self.length
        return (
            float(np.interp(s, self.s, self.x)),
            float(np.interp(s, self.s, self.y)),
            float(np.interp(s, self.s, self.z)),
            float(np.interp(s, self.s, self.heading)),
        )


DEFAULT_LAYOUT: tuple[Straight | Corner, ...] = (
    Straight(400.0),
    Corner("T1", 90.0, 50.0, 95.0, 130.0, 0.92),
    Straight(250.0),
    Corner("T2", -60.0, 70.0, 120.0, 90.0, 0.80),
    Straight(180.0),
    Corner("T3", 60.0, 70.0, 125.0, 70.0, 0.75),
    Straight(500.0),
    Corner("T4", 120.0, 25.0, 70.0, 170.0, 0.95),
    Straight(350.0),
    Corner("T5", 90.0, 90.0, 140.0, 80.0, 0.85),
    Straight(300.0),
    Corner("T6", 60.0, 120.0, 165.0, 60.0, 0.70),
    Straight(400.0),
)


def _integrate(layout: tuple[Straight | Corner, ...], ds: float = 0.05):
    """Return endpoint and per-straight headings of a layout (heading starts at 0)."""
    x = z = heading = 0.0
    straight_headings = []
    for seg in layout:
        if isinstance(seg, Straight):
            straight_headings.append(heading)
            x += seg.length * math.cos(heading)
            z += seg.length * math.sin(heading)
        else:
            arc = abs(math.radians(seg.angle_deg)) * seg.radius
            n = max(1, int(round(arc / ds)))
            dtheta = -math.radians(seg.angle_deg) / n   # right turn = clockwise
            step = arc / n
            for _ in range(n):
                mid = heading + dtheta / 2
                x += step * math.cos(mid)
                z += step * math.sin(mid)
                heading += dtheta
    return np.array([x, z]), straight_headings


def close_layout(layout: tuple[Straight | Corner, ...], min_straight: float = 100.0):
    """Adjust two straights so the track closes exactly.

    Total turning must be 360 deg. The first and last straights (either side
    of the start/finish line) are never changed. Among the other straight
    pairs, picks the one with the smallest total change that keeps every
    straight >= ``min_straight``.
    """
    turning = sum(seg.angle_deg for seg in layout if isinstance(seg, Corner))
    if abs(abs(turning) - 360.0) > 1e-9:
        raise ValueError(f"total turning must be +-360 deg, got {turning}")
    err, headings = _integrate(layout)
    straight_idx = [i for i, seg in enumerate(layout) if isinstance(seg, Straight)]
    best = None
    for a, b in combinations(range(1, len(straight_idx) - 1), 2):
        ua = np.array([math.cos(headings[a]), math.sin(headings[a])])
        ub = np.array([math.cos(headings[b]), math.sin(headings[b])])
        m = np.column_stack([ua, ub])
        if abs(np.linalg.det(m)) < 0.2:
            continue
        da, db = np.linalg.solve(m, -err)
        la = layout[straight_idx[a]].length + da
        lb = layout[straight_idx[b]].length + db
        if min(la, lb) < min_straight:
            continue
        cost = abs(da) + abs(db)
        if best is None or cost < best[0]:
            best = (cost, a, b, la, lb)
    if best is None:
        raise ValueError("cannot close layout with positive straights")
    _, a, b, la, lb = best
    out = list(layout)
    out[straight_idx[a]] = Straight(float(la))
    out[straight_idx[b]] = Straight(float(lb))
    return tuple(out)


def build_track(
    layout: tuple[Straight | Corner, ...] = DEFAULT_LAYOUT,
    name: str = "Synthetic Ring",
    width: float = 12.0,
) -> SyntheticTrack:
    layout = close_layout(layout)
    # piecewise curvature on a fine grid (same discretisation as _integrate),
    # then resample to 1 m
    ds = 0.05
    kappa_parts, step_parts, corners = [], [], []
    s_cursor = 0.0
    for seg in layout:
        if isinstance(seg, Straight):
            n = max(1, int(round(seg.length / ds)))
            kappa_parts.append(np.zeros(n))
            step_parts.append(np.full(n, seg.length / n))
            s_cursor += seg.length
        else:
            arc = abs(math.radians(seg.angle_deg)) * seg.radius
            n = max(1, int(round(arc / ds)))
            kappa_parts.append(np.full(n, math.copysign(1.0 / seg.radius, seg.angle_deg)))
            step_parts.append(np.full(n, arc / n))
            corners.append(
                TrackCorner(
                    index=len(corners) + 1,
                    name=seg.name,
                    angle_deg=seg.angle_deg,
                    radius=seg.radius,
                    start_s=s_cursor,
                    apex_s=s_cursor + arc / 2,
                    end_s=s_cursor + arc,
                    vmin_kmh=seg.vmin_kmh,
                    brake_dist=seg.brake_dist,
                    brake_peak=seg.brake_peak,
                )
            )
            s_cursor += arc
    kappa_fine = np.concatenate(kappa_parts)
    steps = np.concatenate(step_parts)
    length = float(steps.sum())
    heading_fine = np.concatenate([[0.0], np.cumsum(-kappa_fine * steps)])
    mid = (heading_fine[:-1] + heading_fine[1:]) / 2
    x_fine = np.concatenate([[0.0], np.cumsum(np.cos(mid) * steps)])
    z_fine = np.concatenate([[0.0], np.cumsum(np.sin(mid) * steps)])
    s_fine = np.concatenate([[0.0], np.cumsum(steps)])
    closure = float(math.hypot(x_fine[-1], z_fine[-1]))

    s = np.arange(0.0, math.floor(length) + 1.0)
    if s[-1] < length:
        s = np.append(s, length)
    kappa = np.interp(s, (s_fine[:-1] + s_fine[1:]) / 2, kappa_fine)
    return SyntheticTrack(
        name=name,
        length=length,
        width=width,
        corners=corners,
        s=s,
        x=np.interp(s, s_fine, x_fine),
        z=np.interp(s, s_fine, z_fine),
        y=3.0 * np.sin(2 * np.pi * s / length),
        heading=np.interp(s, s_fine, heading_fine),
        curvature=kappa,
        closure_error=closure,
    )


# --------------------------------------------------------------------------- truth


@dataclass
class CornerTruth:
    corner: int             # TrackCorner.index
    brake_point: float      # lap distance where braking starts (m)
    apex: float             # lap distance of the speed minimum (m)
    vmin_kmh: float
    brake_peak: float
    throttle_on: float      # lap distance where throttle crosses 10 %


@dataclass
class LapTruth:
    session_lap: int        # lap_number within the session
    kind: LapKind
    lap_time: float = 0.0
    corners: list[CornerTruth] = field(default_factory=list)
    invalid_from: float | None = None
    spin_at: float | None = None
    pit_lane: tuple[float, float] | None = None


@dataclass
class SyntheticScenario:
    laps: tuple[LapKind, ...] = ("out", "flying", "flying", "flying", "flying", "in")
    seed: int = 397
    rate_hz: float = 100.0
    scoring_rate_hz: float = 5.0
    brake_sd_m: float = 2.0
    vmin_sd_kmh: float = 1.0
    lateral_sd_m: float = 0.3
    pedal_noise: float = 0.004
    speed_noise_ms: float = 0.03
    pit_speed_kmh: float = 80.0
    pit_exit_s: float = 200.0
    pit_entry_from_end_m: float = 250.0
    spin_after_corner: int = 4        # spin happens 120 m after this corner's apex
    invalid_from_corner: int = 3      # invalid lap: flag raised at this corner's apex
    session_change_after_lap: int | None = None
    # deliberate driving differences: (lap index, corner index, brake earlier by m, Vmin change km/h)
    corner_offsets: tuple[tuple[int, int, float, float], ...] = ()
    abrupt_end_after_s: float | None = None
    track_name: str = "Synthetic Ring"
    vehicle_name: str = "Synthetic GT3 #397"
    vehicle_model: str = "Synthetic GT3"
    vehicle_class: str = "GT3"
    compound: str = "Medium"


# --------------------------------------------------------------------------- lap model

A0 = 9.0                    # m/s^2 traction-limited acceleration at low speed
V_TOP = 85.0                # m/s
GEAR_UP_KMH = (0, 75, 110, 145, 180, 220, 260)
THROTTLE_PICKUP_M = 3.0
THROTTLE_RAMP_M = 25.0
BRAKE_RAMP_S = 0.05


@dataclass
class _Constraint:
    corner: int             # 0 = pseudo (spin / pit entry)
    brake_point: float
    apex: float
    vmin: float             # m/s
    brake_peak: float


@dataclass
class _LapProfile:
    v: np.ndarray
    throttle: np.ndarray
    brake: np.ndarray
    yaw_override: np.ndarray
    lateral: np.ndarray     # racing-line offset (m, + = right)
    v_end: float


def _gear(speed_kmh: float) -> int:
    g = 1
    for i, up in enumerate(GEAR_UP_KMH[1:], start=1):
        if speed_kmh >= up:
            g = i + 1
    return g


def _rpm(speed_kmh: float, gear: int) -> float:
    lo = GEAR_UP_KMH[gear - 1]
    hi = GEAR_UP_KMH[gear] if gear < len(GEAR_UP_KMH) else 310.0
    return 4000.0 + 4000.0 * min(1.0, max(0.0, (speed_kmh - lo) / (hi - lo)))


class _LapModel:
    def __init__(self, track: SyntheticTrack, scenario: SyntheticScenario, rng: np.random.Generator):
        self.track = track
        self.sc = scenario
        self.rng = rng

    def plan(self, kind: LapKind, lap_number: int, lap_index: int = -1) -> tuple[list[_Constraint], LapTruth]:
        sc, rng, L = self.sc, self.rng, self.track.length
        offsets = {c: (b, v) for li, c, b, v in sc.corner_offsets if li == lap_index}
        truth = LapTruth(session_lap=lap_number, kind=kind)
        constraints: list[_Constraint] = []
        prev_apex = -math.inf
        for c in self.track.corners:
            brake = c.brake_dist + float(np.clip(rng.normal(0, sc.brake_sd_m), -3 * sc.brake_sd_m, 3 * sc.brake_sd_m))
            vmin_kmh = c.vmin_kmh + float(np.clip(rng.normal(0, sc.vmin_sd_kmh), -3 * sc.vmin_sd_kmh, 3 * sc.vmin_sd_kmh))
            peak = float(np.clip(c.brake_peak + rng.normal(0, 0.02), 0.3, 1.0))
            extra_brake, extra_vmin = offsets.get(c.index, (0.0, 0.0))
            brake += extra_brake
            vmin_kmh += extra_vmin
            b = c.apex_s - brake
            if b <= prev_apex + 30.0:
                raise ValueError(f"corner {c.name}: braking point overlaps previous corner")
            prev_apex = c.apex_s
            constraints.append(_Constraint(c.index, b, c.apex_s, vmin_kmh * KMH, peak))
            truth.corners.append(
                CornerTruth(c.index, b, c.apex_s, vmin_kmh, peak,
                            c.apex_s + THROTTLE_PICKUP_M + 0.10 * THROTTLE_RAMP_M)
            )
        if kind == "spin":
            corner = self.track.corners[sc.spin_after_corner - 1]
            at = corner.apex_s + 120.0
            constraints.append(_Constraint(0, at - 25.0, at, 15.0 * KMH, 1.0))
            truth.spin_at = at
        if kind == "invalid":
            truth.invalid_from = self.track.corners[sc.invalid_from_corner - 1].apex_s
        if kind == "in":
            entry = L - sc.pit_entry_from_end_m
            constraints.append(_Constraint(0, entry - 80.0, entry, sc.pit_speed_kmh * KMH, 0.6))
            truth.pit_lane = (entry, L)
        if kind == "out":
            truth.pit_lane = (0.0, sc.pit_exit_s)
        constraints.sort(key=lambda k: k.apex)
        return constraints, truth

    def profile(self, kind: LapKind, constraints: list[_Constraint], truth: LapTruth, v_start: float) -> _LapProfile:
        sc, track = self.sc, self.track
        s = track.s
        n = len(s)
        v = np.empty(n)
        throttle = np.ones(n)
        brake = np.zeros(n)
        yaw = np.full(n, np.nan)
        pit_cap = sc.pit_speed_kmh * KMH

        def cap(si: float) -> float:
            if truth.pit_lane and truth.pit_lane[0] <= si <= truth.pit_lane[1]:
                if kind == "out" or si >= truth.pit_lane[0]:
                    return pit_cap
            return math.inf

        v[0] = min(v_start, cap(0.0))
        ci = 0
        last_apex = -math.inf
        i = 0
        while i < n - 1:
            nxt = constraints[ci] if ci < len(constraints) else None
            if nxt is not None and s[i] >= nxt.brake_point:
                # braking zone [i, apex]
                ia = int(np.searchsorted(s, nxt.apex))
                vb = v[i]
                if vb <= nxt.vmin + 2.0:
                    raise ValueError(f"no braking needed before corner {nxt.corner}")
                span = nxt.apex - s[i]
                ramp = max(vb * BRAKE_RAMP_S, 0.5)
                trail = 0.35 * span
                for j in range(i, min(ia, n - 1) + 1):
                    d = max(nxt.apex - s[j], 0.0)
                    v[j] = math.sqrt(nxt.vmin**2 + (vb**2 - nxt.vmin**2) * d / span)
                    into = s[j] - s[i]
                    if into < ramp:
                        brake[j] = nxt.brake_peak * into / ramp
                    elif d > trail:
                        brake[j] = nxt.brake_peak
                    else:
                        brake[j] = nxt.brake_peak * d / trail
                    throttle[j] = 0.0
                if nxt.corner == 0 and truth.spin_at is not None:
                    yaw[(s >= nxt.apex - 25.0) & (s <= nxt.apex + 15.0)] = 2.5
                last_apex = nxt.apex
                i = min(ia, n - 1)
                ci += 1
                continue
            # acceleration
            a = A0 * (1.0 - (v[i] / V_TOP) ** 2)
            v_next = math.sqrt(v[i] ** 2 + 2.0 * a * (s[i + 1] - s[i]))
            limit = cap(s[i + 1])
            if v_next > limit:
                v_next = limit
                throttle[i + 1] = 0.35
            else:
                throttle[i + 1] = float(np.clip((s[i + 1] - last_apex - THROTTLE_PICKUP_M) / THROTTLE_RAMP_M, 0.0, 1.0))
            v[i + 1] = v_next
            i += 1
        # throttle at s=0 continues the previous lap's state
        throttle[0] = throttle[1]

        lateral = np.zeros(n)
        for c in track.corners:
            span = max(c.end_s - c.start_s, 40.0)
            lateral += c.direction * (track.width / 2 - 1.0) * (
                2.0 * np.exp(-(((s - c.apex_s) / (span * 0.6)) ** 2)) - 1.0
            ) * np.exp(-(((s - c.apex_s) / (span * 1.5)) ** 2))
        wobble = self.rng.normal(0, self.sc.lateral_sd_m, 4)
        lateral += wobble[0] * np.sin(2 * np.pi * s / track.length * 3 + wobble[1]) + wobble[2] * np.sin(
            2 * np.pi * s / track.length * 7 + wobble[3]
        )
        lateral = np.clip(lateral, -track.width / 2 + 0.5, track.width / 2 - 0.5)
        return _LapProfile(v, throttle, brake, yaw, lateral, float(v[-1]))


# --------------------------------------------------------------------------- source


class SyntheticSource(TelemetrySource):
    """Deterministic (seeded) synthetic session through the TelemetrySource interface."""

    name = "synthetic"

    def __init__(
        self,
        scenario: SyntheticScenario | None = None,
        track: SyntheticTrack | None = None,
        speed: float | None = None,
        batch: int = 256,
        clock: Callable[[], float] = time.perf_counter,
        clock_ns: Callable[[], int] = time.perf_counter_ns,
    ) -> None:
        super().__init__()
        self.scenario = scenario or SyntheticScenario()
        self.track = track or build_track(name=self.scenario.track_name)
        self.speed = speed
        self.batch = batch
        self._clock = clock
        self._clock_ns = clock_ns
        self.truth: list[LapTruth] = []
        self.sample_s: list[float] = []      # true lap distance of each telemetry sample, in order
        self._events: list[Event] = self._generate()
        self._pos = 0
        self._t0_wall = 0.0
        self._t0_game: float | None = None

    # -- generation ---------------------------------------------------------
    def _session_info(self, session: int) -> SessionInfo:
        sc = self.scenario
        return SessionInfo(
            source="synthetic",
            track_name=self.track.name,
            track_length=self.track.length,
            vehicle_name=sc.vehicle_name,
            vehicle_model=sc.vehicle_model,
            vehicle_class=sc.vehicle_class,
            session=session,
            front_compound=sc.compound,
            rear_compound=sc.compound,
            ambient_temp=22.0,
            track_temp=30.0,
        )

    def _generate(self) -> list[Event]:
        sc, track = self.scenario, self.track
        rng = np.random.default_rng(sc.seed)
        model = _LapModel(track, sc, rng)
        dt = 1.0 / sc.rate_hz
        scoring_every = max(1, int(round(sc.rate_hz / sc.scoring_rate_hz)))
        L = track.length

        events: list[Event] = [self._session_info(1)]
        session = 1
        t = 0.0
        step = 0
        lap_number = 0
        completed: list[LapTruth] = []
        session_completed: list[LapTruth] = []
        v_carry = sc.pit_speed_kmh * KMH
        s = 0.0
        lap_start_t = 0.0
        sector_times = [-1.0, -1.0]
        last_s1 = last_s2 = last_lap = -1.0
        ended_abruptly = False

        for lap_index, kind in enumerate(sc.laps):
            constraints, truth = model.plan(kind, lap_number, lap_index)
            prof = model.profile(kind, constraints, truth, v_carry)
            v_of = lambda x: float(np.interp(x, track.s, prof.v))
            cur_s1 = cur_s2 = -1.0
            while True:
                # sample at the current (t, s)
                vx = v_of(s)
                x, y, z, heading = track.point(s)
                kappa = float(np.interp(s, track.s, track.curvature))
                lat = float(np.interp(s, track.s, prof.lateral))
                # offset to the right of travel: right normal = (sin h, -cos h)
                x += lat * math.sin(heading)
                z += -lat * math.cos(heading)
                ahead = min(s + 1.0, L)
                dv_ds = (v_of(ahead) - v_of(max(ahead - 1.0, 0.0)))
                yaw_over = float(np.interp(s, track.s, prof.yaw_override))
                yaw_rate = yaw_over if not math.isnan(yaw_over) else vx * kappa
                speed_noisy = vx + rng.normal(0, sc.speed_noise_ms)
                gear = _gear(vx / KMH)
                in_pit = bool(truth.pit_lane and truth.pit_lane[0] <= s <= truth.pit_lane[1])
                sector_idx = 0 if s < L / 3 else (1 if s < 2 * L / 3 else 2)
                invalid = truth.invalid_from is not None and s >= truth.invalid_from
                noise = rng.normal(0, sc.pedal_noise, 3)
                self.sample_s.append(s)
                events.append(
                    TelemetrySample(
                        elapsed_time=round(t, 6),
                        lap_number=lap_number,
                        pos_x=x, pos_y=y, pos_z=z,
                        vel_x=0.0, vel_y=0.0, vel_z=speed_noisy,
                        accel_x=vx * vx * kappa, accel_y=0.0, accel_z=vx * dv_ds,
                        yaw_rate=yaw_rate,
                        throttle=float(np.clip(np.interp(s, track.s, prof.throttle) + noise[0], 0, 1)),
                        brake=float(np.clip(np.interp(s, track.s, prof.brake) + noise[1], 0, 1)),
                        clutch=0.0,
                        steering=float(np.clip(kappa * 12.0, -1, 1)),
                        gear=gear,
                        rpm=_rpm(vx / KMH, gear),
                        current_sector=(sector_idx | -0x80000000) if in_pit else sector_idx,
                        lap_invalidated=invalid,
                    )
                )
                if step % scoring_every == 0:
                    best = min((lt.lap_time for lt in session_completed if lt.kind != "invalid"), default=-1.0)
                    events.append(
                        ScoringSample(
                            current_et=round(t, 6),
                            lap_dist=s,
                            track_length=L,
                            total_laps=len(session_completed),
                            sector=(sector_idx + 1) % 3,
                            in_pits=in_pit,
                            pit_state=0,
                            in_garage=False,
                            count_lap_flag=2,
                            last_lap_time=last_lap,
                            last_sector1=last_s1,
                            last_sector2=last_s2,
                            best_lap_time=best,
                            lap_start_et=lap_start_t,
                            session=session,
                            game_phase=5,
                            raining=0.0,
                            avg_path_wetness=0.0,
                        )
                    )
                step += 1
                if sc.abrupt_end_after_s is not None and t >= sc.abrupt_end_after_s:
                    ended_abruptly = True
                    break
                # advance (midpoint integration of ds/dt = v(s))
                v1 = v_of(s)
                v_mid = v_of(min(s + v1 * dt / 2, L))
                s_new = s + v_mid * dt
                t_new = t + dt
                for k, boundary in enumerate((L / 3, 2 * L / 3)):
                    if s < boundary <= s_new:
                        tc = t + dt * (boundary - s) / (s_new - s)
                        if k == 0:
                            cur_s1 = tc - lap_start_t
                        else:
                            cur_s2 = tc - lap_start_t
                if s_new >= L:
                    t_cross = t + dt * (L - s) / (s_new - s)
                    truth.lap_time = t_cross - lap_start_t
                    last_lap, last_s1, last_s2 = truth.lap_time, cur_s1, cur_s2
                    lap_start_t = t_cross
                    s = s_new - L
                    t = t_new
                    break
                s, t = s_new, t_new
            if ended_abruptly:
                truth.lap_time = 0.0
                self.truth.append(truth)
                break
            self.truth.append(truth)
            completed.append(truth)
            session_completed.append(truth)
            v_carry = prof.v_end
            lap_number += 1
            if sc.session_change_after_lap is not None and lap_index == sc.session_change_after_lap:
                session += 1
                events.append(self._session_info(session))
                t = 0.0
                lap_start_t = 0.0
                lap_number = 0
                session_completed = []
                last_s1 = last_s2 = last_lap = -1.0
        if ended_abruptly:
            events.append(SourceStatus(SourceState.STALE, "synthetic: game stopped updating"))
            events.append(SourceStatus(SourceState.DISCONNECTED, "synthetic: game closed"))
        return events

    # -- TelemetrySource ------------------------------------------------------
    @property
    def events(self) -> list[Event]:
        return self._events

    def open(self) -> None:
        self._pos = 0
        self._t0_game = None
        self.state = SourceState.CONNECTING

    def _due(self, event: Event) -> bool:
        if self.speed is None:
            return True
        game_t = event.elapsed_time if isinstance(event, TelemetrySample) else (
            event.current_et if isinstance(event, ScoringSample) else None)
        if game_t is None:
            return True
        if self._t0_game is None or game_t < self._t0_game:   # first sample or session restart
            self._t0_game = game_t
            self._t0_wall = self._clock()
            return True
        return (self._clock() - self._t0_wall) * self.speed >= game_t - self._t0_game

    def read(self) -> list[Event]:
        if self.finished:
            return []
        out: list[Event] = []
        if self.state == SourceState.CONNECTING:
            out.append(self._status(SourceState.CONNECTED, "synthetic", self._clock_ns()))
        limit = self.batch if self.speed is None else 1_000_000
        while len(out) < limit and self._pos < len(self._events):
            proto = self._events[self._pos]
            if not self._due(proto):
                break
            self._pos += 1
            if isinstance(proto, SourceStatus):
                out.append(self._status(proto.state, proto.message, self._clock_ns()))
                continue
            event = type(proto)(**{k: getattr(proto, k) for k in proto.__slots__})
            event.host_ns = self._clock_ns()
            out.append(event)
        if self._pos >= len(self._events) and not self.finished:
            out.append(self._status(SourceState.ENDED, "end of synthetic session", self._clock_ns()))
        return out

    def close(self) -> None:
        pass
