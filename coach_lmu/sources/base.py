"""Source-independent event types and the TelemetrySource interface.

Every source (live LMU shared memory, replay of a recording, synthetic
generator) produces the same stream of events. Downstream stages never know
which source they are fed by.
"""

from __future__ import annotations

import enum
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, fields
from typing import ClassVar, Iterator, Union


class SourceState(enum.Enum):
    CONNECTING = "connecting"    # waiting for the game / buffer
    CONNECTED = "connected"      # samples are flowing
    STALE = "stale"              # buffer open but no new samples (game paused/closed?)
    DISCONNECTED = "disconnected"
    ENDED = "ended"              # finite source exhausted (replay, synthetic)
    ERROR = "error"              # unrecoverable (e.g. layout/version mismatch)


@dataclass(slots=True)
class TelemetrySample:
    """One physics frame of the player's car (~100 Hz in LMU).

    Coordinates and units follow the game: metres, m/s, m/s^2, rad/s.
    Lap distance is NOT part of the native telemetry block; it is
    reconstructed downstream (ADR-0004).
    """

    elapsed_time: float          # game session clock (s)
    lap_number: int
    pos_x: float
    pos_y: float
    pos_z: float
    vel_x: float                 # local vehicle coordinates
    vel_y: float
    vel_z: float
    accel_x: float               # local vehicle coordinates
    accel_y: float
    accel_z: float
    yaw_rate: float              # local rotation about the vertical axis (rad/s)
    throttle: float              # 0..1, unfiltered (driver input)
    brake: float                 # 0..1
    clutch: float                # 0..1
    steering: float              # -1..1
    gear: int                    # -1 reverse, 0 neutral
    rpm: float
    current_sector: int          # raw mCurrentSector (sign bit = pit lane)
    lap_invalidated: bool
    host_ns: int = 0             # perf_counter_ns() when read (latency only)

    @property
    def speed(self) -> float:
        return (self.vel_x**2 + self.vel_y**2 + self.vel_z**2) ** 0.5

    @property
    def in_pit_lane(self) -> bool:
        return self.current_sector < 0


@dataclass(slots=True)
class ScoringSample:
    """Player scoring row plus session-wide scoring info (~5 Hz in LMU)."""

    current_et: float            # scoring clock (s), same timebase as elapsed_time
    lap_dist: float              # distance into lap (m)
    track_length: float          # full lap length (m)
    total_laps: int              # completed laps
    sector: int                  # raw mSector (0 = S3, 1 = S1, 2 = S2)
    in_pits: bool
    pit_state: int
    in_garage: bool
    count_lap_flag: int
    last_lap_time: float
    last_sector1: float
    last_sector2: float          # cumulative S1 + S2
    best_lap_time: float
    lap_start_et: float
    session: int
    game_phase: int
    raining: float
    avg_path_wetness: float
    host_ns: int = 0


@dataclass(slots=True)
class SessionInfo:
    """Emitted on connect and whenever the session changes."""

    source: str                  # "lmu", "replay", "synthetic"
    track_name: str
    track_length: float
    vehicle_name: str
    vehicle_model: str
    vehicle_class: str
    session: int
    front_compound: str = ""
    rear_compound: str = ""
    ambient_temp: float = 0.0
    track_temp: float = 0.0
    raining: float = 0.0
    avg_path_wetness: float = 0.0
    game_version: int = 0
    host_ns: int = 0


@dataclass(slots=True)
class SourceStatus:
    state: SourceState
    message: str = ""
    host_ns: int = 0


@dataclass(slots=True)
class RaceCar:
    """One car at one scoring update. ``car`` is the game's slot id, never a person."""

    car: int
    player: bool
    vclass: str
    place: int
    laps: int                    # completed
    lap_dist: float
    speed: float                 # m/s
    last_lap: float              # <= 0: none
    best_lap: float
    in_pits: bool
    behind_leader: float         # s
    laps_behind_leader: int
    ahead_m: float               # position in the player's own frame
    left_m: float
    stops: int = 0               # as the game counts them


@dataclass(slots=True)
class RaceFrame:
    """The whole field at one scoring update (5 Hz). Live only: not recorded."""

    et: float
    time_left: float | None      # s; None: no time limit
    max_laps: int | None         # None: no lap limit
    session: int                 # 10-13: race
    phase: int                   # 5: green flag
    track_length: float
    fuel: float                  # litres
    fuel_capacity: float
    energy: float                # share 0..1; 0: the car does not use it
    cars: tuple[RaceCar, ...]


@dataclass(slots=True)
class RivalFrame:
    """New data of another car of the player's model. ``car`` is the game's slot id, never a person.

    Not recorded and not sent to the HUD: only the rival stage (ADR-0013) reads it.
    """

    car: int
    model: str
    compound: str
    telemetry: TelemetrySample | None = None
    scoring: ScoringSample | None = None
    fuel: float | None = None    # share of the tank; None: the game does not publish it


@dataclass(slots=True)
class FuelSample:
    """The player's fuel as a share of the tank, at the session start and whenever it changes. Recorded."""

    fuel: float


@dataclass(slots=True)
class Compound:
    """The player's tyres, whenever the game names other ones than before. Recorded.

    At the start of a session LMU can still name the default tyre, and a stop can change it.
    """

    front: str
    rear: str


@dataclass(slots=True)
class TrackState:
    """Track and weather, at the session start and whenever they change. Recorded."""

    grip: int | None             # rubber: 0 green, 1 low, 2 medium, 3 high, 4 saturated; None: a value we do not know
    track_temp: float            # Celsius
    ambient_temp: float
    raining: float               # 0..1
    wetness: float               # 0..1 on the racing line: average, driest and wettest point
    wetness_min: float
    wetness_max: float


# Per wheel (front left, front right, rear left, rear right), as the game publishes them. Temperatures in kelvin,
# pressure in kPa, lengths in metres, load in newtons.
WHEEL_FIELDS = ("surface_left", "surface_center", "surface_right", "inner_left", "inner_center", "inner_right",
                "carcass", "optimal", "pressure", "wear", "brake_temp", "ride_height", "deflection", "load",
                "lateral_slip", "camber")
CAR_FIELDS = ("front_ride_height", "rear_ride_height", "front_downforce", "rear_downforce", "rear_brake_bias",
              "fuel", "virtual_energy", "abs_active", "tc_active", "abs", "tc", "front_antisway", "rear_antisway")


@dataclass(slots=True)
class CarState:
    """Tyres, suspension and aids of the player's car, a few times per second. Recorded for the setup advice."""

    elapsed_time: float
    car: tuple[float, ...]        # CAR_FIELDS
    wheels: tuple[float, ...]     # 4 x WHEEL_FIELDS


@dataclass(slots=True, eq=False)
class RivalLap:
    """A complete, checked lap of another car, on the 1 m grid. Recorded."""

    vehicle_model: str
    track_name: str
    track_length: float
    compound: str
    raining: float
    avg_path_wetness: float
    lap_time: float
    step: float
    channels: dict               # LapTrace channel -> float32 array
    fuel: float | None = None    # share of the tank at the start of the lap; None: not published


Event = Union[TelemetrySample, ScoringSample, SessionInfo, SourceStatus, RivalFrame, RivalLap, FuelSample, Compound, TrackState, CarState, RaceFrame]


def as_dict(event: Event) -> dict:
    return {f.name: getattr(event, f.name) for f in fields(event)}


class TelemetrySource(ABC):
    """A producer of Events.

    Contract:
    - ``open()`` acquires resources; it must not block for long.
    - ``read()`` returns promptly with the events available now (possibly
      an empty list). A source may wait a few milliseconds for the game's
      next frame (LmuNativeSource: <= 5 ms), never longer. It is called from
      a dedicated thread.
    - ``state`` reflects the last emitted SourceStatus.
    - A finite source emits ``SourceStatus(ENDED)`` once and then returns [].
    - ``close()`` is idempotent.
    """

    name: ClassVar[str] = "abstract"

    def __init__(self) -> None:
        self.state = SourceState.DISCONNECTED

    @abstractmethod
    def open(self) -> None: ...

    @abstractmethod
    def read(self) -> list[Event]: ...

    @abstractmethod
    def close(self) -> None: ...

    @property
    def finished(self) -> bool:
        return self.state in (SourceState.ENDED, SourceState.ERROR)

    def _status(self, state: SourceState, message: str = "", host_ns: int = 0) -> SourceStatus:
        self.state = state
        return SourceStatus(state, message, host_ns)

    def __enter__(self) -> "TelemetrySource":
        self.open()
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def iter_all(self) -> Iterator[Event]:
        """Drain a finite source synchronously (tests, offline tools)."""
        while not self.finished:
            yield from self.read()
