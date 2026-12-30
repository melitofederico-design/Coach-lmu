"""Which laps may become (or be compared with) the reference (brief §2). Pure."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from coach_lmu.core.laps import RawLap, lap_time_of

# Italian reasons shown to the user
INVALID = "non valido (track limits)"
OUT_LAP = "out lap"
IN_LAP = "in lap"
PIT = "passaggio ai box"
SPIN = "testacoda o incidente"
INCOMPLETE = "giro incompleto"
FEW_SAMPLES = "campioni insufficienti"
WARM_UP = "riscaldamento"


@dataclass
class LapStatus:
    reasons: list[str] = field(default_factory=list)
    sample_fraction: float = 1.0
    spin_at_t: float | None = None

    @property
    def valid(self) -> bool:
        return not self.reasons


def _spin(lap: RawLap, cfg: dict) -> float | None:
    """Return the time of a spin / incident, or None."""
    t = lap.t
    # anomalous yaw, sustained
    over = np.abs(lap.yaw_rate) > cfg["spin_yaw_rate_rad_s"]
    if over.any():
        idx = np.flatnonzero(over)
        start = idx[0]
        for a, b in zip(idx, idx[1:]):
            if b != a + 1:
                start = b
                continue
            if t[b] - t[start] >= cfg["spin_yaw_min_duration_s"]:
                return float(t[start])
    # sudden speed collapse without matching braking (wall contact)
    drop = cfg["spin_speed_drop_kmh"] / 3.6
    window = cfg["spin_speed_drop_window_s"]
    j = 0
    n = len(t)
    for i in range(n):
        while j < n - 1 and t[j] < t[i] + window:
            j += 1
        if lap.speed[i] - lap.speed[j] > drop and float(np.max(lap.brake[i:j + 1])) < cfg["spin_max_brake"]:
            return float(t[i])
    return None


def classify(lap: RawLap, cfg: dict, rate_hz: float) -> LapStatus:
    """Apply the exclusion rules. ``cfg`` is the ``[lap_filter]`` section."""
    return with_rate(examine(lap, cfg), lap.n, lap_time_of(lap), cfg, rate_hz)


def with_rate(st: LapStatus, samples: int, seconds: float, cfg: dict, rate_hz: float) -> LapStatus:
    """A new status with the rule on the missing samples too."""
    expected = seconds * rate_hz
    share = samples / expected if expected > 0 else 0.0
    reasons = [r for r in st.reasons if r != SPIN]
    if share < cfg["min_sample_fraction"]:
        reasons.append(FEW_SAMPLES)
    return replace(st, reasons=reasons + [r for r in st.reasons if r == SPIN], sample_fraction=share)


def examine(lap: RawLap, cfg: dict) -> LapStatus:
    """The rules that look at this lap only."""
    st = LapStatus()
    if lap.invalidated or not (lap.counted or lap.in_pit.any()):      # no time after the pits is normal
        st.reasons.append(INVALID)
    if lap.in_pit.any():
        pit_idx = np.flatnonzero(lap.in_pit)
        if lap.in_pit[0] or pit_idx[0] < lap.n / 2:
            st.reasons.append(OUT_LAP)
        if lap.in_pit[-1] or pit_idx[-1] >= lap.n / 2:
            st.reasons.append(IN_LAP)
        if not (lap.in_pit[0] or lap.in_pit[-1]):
            st.reasons.append(PIT)
    if not lap.closed:
        st.reasons.append(INCOMPLETE)
    elif lap.distance is not None and lap.track_length > 0:
        if lap.distance[0] > 0.02 * lap.track_length or lap.distance[-1] < 0.98 * lap.track_length:
            st.reasons.append(INCOMPLETE)
    st.spin_at_t = _spin(lap, cfg)
    if st.spin_at_t is not None:
        st.reasons.append(SPIN)
    return st


def mark_warm_up(laps: list[tuple[int, LapStatus]], n: int, first_lap: int = 0) -> None:
    """Add WARM_UP to the first ``n`` laps after leaving the pits, or after the start of a session or recording.

    ``laps``: (game session, status) of every lap, in order. ``first_lap``: the game's number of the first one: a
    recording started on track after more than ``n`` laps goes on with a stint already warm.
    """
    session, driven = None, 0
    for i, (game_session, st) in enumerate(laps):
        if game_session != session:
            session, driven = game_session, 0
        if OUT_LAP in st.reasons or (i == 0 and INCOMPLETE in st.reasons):
            driven = n if i == 0 and OUT_LAP not in st.reasons and first_lap > n else 0
            continue
        driven += 1
        if driven <= n:
            st.reasons.append(WARM_UP)


def telemetry_rate(laps: list[RawLap]) -> float:
    return rate_of([np.diff(lap.t) for lap in laps if lap.n > 1])


def rate_of(gaps: list[np.ndarray]) -> float:
    """From the times between one sample and the next, lap by lap."""
    gaps = np.concatenate(gaps or [np.array([])])
    gaps = gaps[gaps > 0]
    return float(1.0 / np.median(gaps)) if len(gaps) else 0.0
