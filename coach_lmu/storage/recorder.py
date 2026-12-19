"""Recorder stage: drains a queue of events into a .clmu file on its own thread."""

from __future__ import annotations

import queue
import threading

from coach_lmu.sources.base import SourceState, SourceStatus
from coach_lmu.storage.recording import RecordingWriter

_TERMINAL = (SourceState.ENDED, SourceState.ERROR)


class RecorderThread(threading.Thread):
    def __init__(self, events: queue.Queue, writer: RecordingWriter) -> None:
        super().__init__(name="recorder", daemon=True)
        self.events = events
        self.writer = writer
        self._stop_event = threading.Event()
        self.error: BaseException | None = None

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        try:
            while True:
                try:
                    event = self.events.get(timeout=0.1)
                except queue.Empty:
                    if self._stop_event.is_set():
                        break
                    continue
                self.writer.write(event)
                if isinstance(event, SourceStatus) and event.state in _TERMINAL:
                    break
        except BaseException as exc:
            self.error = exc
        finally:
            self.writer.close()
