"""Recorder stage: drains a queue of events into a .clmu file on its own thread."""

from __future__ import annotations

import queue
import threading
import traceback
from typing import Callable

from coach_lmu.sources.base import SourceState, SourceStatus
from coach_lmu.storage.recording import RecordingWriter

_TERMINAL = (SourceState.ENDED, SourceState.ERROR)


class RecorderThread(threading.Thread):
    """After a write error (disk full) the file stays as it is, ``on_error`` is told once and the queue is still emptied."""

    def __init__(self, events: queue.Queue, writer: RecordingWriter, on_error: Callable[[str], None] | None = None) -> None:
        super().__init__(name="recorder", daemon=True)
        self.events = events
        self.writer = writer
        self.on_error = on_error
        self._stop_event = threading.Event()
        self.error: BaseException | None = None

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        while True:
            try:
                event = self.events.get(timeout=0.1)
            except queue.Empty:
                if self._stop_event.is_set():
                    break
                continue
            if self.error is None:
                try:
                    self.writer.write(event)
                except Exception as exc:
                    self._failed(exc)
            if isinstance(event, SourceStatus) and event.state in _TERMINAL:
                break
        try:
            self.writer.close()
        except OSError as exc:
            if self.error is None:
                self._failed(exc)

    def _failed(self, exc: Exception) -> None:
        self.error = exc
        if self.on_error is not None:
            try:
                self.on_error("".join(traceback.format_exception(exc)))
            except Exception:
                pass
