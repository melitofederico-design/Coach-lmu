"""ReplaySource: plays back a ``.clmu`` recording through the TelemetrySource interface."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable, Iterator

from coach_lmu.sources.base import (
    Event,
    ScoringSample,
    SessionInfo,
    SourceState,
    SourceStatus,
    TelemetrySample,
    TelemetrySource,
)
from coach_lmu.storage.recording import RecordingReader


def _game_time(event: Event) -> float | None:
    if isinstance(event, TelemetrySample):
        return event.elapsed_time
    if isinstance(event, ScoringSample):
        return event.current_et
    return None


class ReplaySource(TelemetrySource):
    """Replays a recording.

    ``speed`` = 1.0 paces events in real time on the game clock; ``speed`` =
    None replays as fast as possible (``batch`` events per read). Recorded
    SourceStatus events are not replayed (they describe the original
    connection), except that the replay itself reports CONNECTED/ENDED.
    ``host_ns`` of replayed samples is restamped at read time so latency is
    measured on this run, not the recorded one.
    """

    name = "replay"

    def __init__(
        self,
        path: Path,
        speed: float | None = None,
        batch: int = 256,
        clock: Callable[[], float] = time.perf_counter,
        clock_ns: Callable[[], int] = time.perf_counter_ns,
    ) -> None:
        super().__init__()
        self.path = Path(path)
        self.speed = speed
        self.batch = batch
        self._clock = clock
        self._clock_ns = clock_ns
        self._reader: RecordingReader | None = None
        self._events: Iterator[Event] | None = None
        self._pending: Event | None = None
        self._t0_wall = 0.0
        self._t0_game: float | None = None
        self._ended_sent = False

    @property
    def truncated(self) -> bool:
        return bool(self._reader and self._reader.info.truncated)

    @property
    def header(self) -> dict:
        return self._reader.info.header if self._reader else {}

    def open(self) -> None:
        self._reader = RecordingReader(self.path)
        self._events = iter(self._reader)
        self._pending = None
        self._t0_game = None
        self._ended_sent = False
        self.state = SourceState.CONNECTING

    def _next(self) -> Event | None:
        while True:
            if self._pending is not None:
                event, self._pending = self._pending, None
                return event
            event = next(self._events, None)
            if event is None or not isinstance(event, SourceStatus):
                return event

    def _due(self, event: Event) -> bool:
        if self.speed is None:
            return True
        game_t = _game_time(event)
        if game_t is None:
            return True
        if self._t0_game is None:
            self._t0_game = game_t
            self._t0_wall = self._clock()
            return True
        return (self._clock() - self._t0_wall) * self.speed >= game_t - self._t0_game

    def read(self) -> list[Event]:
        if self._events is None:
            raise RuntimeError("ReplaySource.read() before open()")
        if self.finished:
            return []
        out: list[Event] = []
        if self.state == SourceState.CONNECTING:
            out.append(self._status(SourceState.CONNECTED, str(self.path), self._clock_ns()))
        limit = self.batch if self.speed is None else 1_000_000
        while len(out) < limit:
            event = self._next()
            if event is None:
                msg = "truncated recording" if self.truncated else "end of recording"
                out.append(self._status(SourceState.ENDED, msg, self._clock_ns()))
                break
            if not self._due(event):
                self._pending = event
                break
            if isinstance(event, (TelemetrySample, ScoringSample, SessionInfo)):
                event.host_ns = self._clock_ns()
            out.append(event)
        return out

    def close(self) -> None:
        if self._reader is not None:
            self._reader.close()
            self._reader = None
        self._events = None
