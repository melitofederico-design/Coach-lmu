"""Acquisition stage: runs a TelemetrySource on its own thread."""

from __future__ import annotations

import queue
import threading
import time
from typing import Callable

from coach_lmu.sources.base import Event, RaceFrame, RivalFrame, SessionInfo, SourceState, SourceStatus, TelemetrySource


class AcquisitionThread(threading.Thread):
    """Polls ``source.read()`` and fans events out to queues.

    Never blocks on a consumer. Bounded queues (live consumers such as the
    HUD) are lossy: when full, a sample is dropped for that queue and counted
    in ``dropped``. SourceStatus events are never dropped: the oldest queued
    event is evicted to make room, so consumers always see ENDED/ERROR.
    Unbounded queues (the recorder) are lossless.
    """

    def __init__(
        self,
        source: TelemetrySource,
        outputs: list[queue.Queue],
        poll_interval_s: float = 0.002,
        sleep: Callable[[float], None] = time.sleep,
        rival_output: queue.Queue | None = None,
        race_output: queue.Queue | None = None,
    ) -> None:
        super().__init__(name=f"acquisition-{source.name}", daemon=True)
        self.source = source
        self.outputs = outputs
        self.poll_interval_s = poll_interval_s
        self.rival_output = rival_output              # frames of the other cars go only here (lossy)
        self.race_output = race_output                # the whole field, for the live worker only (lossy)
        self._sleep = sleep
        self._stop_event = threading.Event()
        self.dropped = [0] * len(outputs)
        self.emitted = 0
        self.error: BaseException | None = None

    def stop(self) -> None:
        self._stop_event.set()

    def _publish(self, event: Event) -> None:
        if isinstance(event, (RivalFrame, SessionInfo)) and self.rival_output is not None:
            try:
                self.rival_output.put_nowait(event)
            except queue.Full:
                pass
        if isinstance(event, RivalFrame):
            return
        if isinstance(event, RaceFrame):
            if self.race_output is not None:
                try:
                    self.race_output.put_nowait(event)
                except queue.Full:
                    pass
            return
        self.emitted += 1
        for i, q in enumerate(self.outputs):
            try:
                q.put_nowait(event)
            except queue.Full:
                self.dropped[i] += 1
                if isinstance(event, SourceStatus):
                    self._force_put(q, event)

    @staticmethod
    def _force_put(q: queue.Queue, event: Event) -> None:
        while True:
            try:
                q.get_nowait()
            except queue.Empty:
                pass
            try:
                q.put_nowait(event)
                return
            except queue.Full:
                continue

    def run(self) -> None:
        try:
            self.source.open()
            while not self._stop_event.is_set():
                events = self.source.read()
                for event in events:
                    self._publish(event)
                if self.source.finished:
                    break
                if not events:
                    self._sleep(self.poll_interval_s)
        except BaseException as exc:  # reported, never silently swallowed
            self.error = exc
            self._publish(SourceStatus(SourceState.ERROR, f"{type(exc).__name__}: {exc}"))
        finally:
            self.source.close()
