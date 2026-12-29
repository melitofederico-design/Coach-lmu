"""One live coaching run (overlay, control panel, audio, threads), used by the CLI and the main window."""

from __future__ import annotations

import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from coach_lmu.live_pipeline import LiveSession
from coach_lmu.sources.base import TelemetrySource
from coach_lmu.storage import paths
from coach_lmu.ui.audio import QtAudio
from coach_lmu.ui.live_app import LiveController
from coach_lmu.ui.overlay import ControlPanel, Overlay, OverlaySettings


class LiveRun(QObject):
    """``done`` is emitted once the session has ended and every thread has stopped."""

    done = Signal()

    def __init__(self, config: dict, source: TelemetrySource, settings: OverlaySettings,
                 settings_path: Path | None, record: bool = True) -> None:
        super().__init__()
        paths.ensure_dirs()
        hud = config["hud"]
        hud["reaction_time_s"] = settings.reaction_time_s
        self.settings = settings
        self.out = paths.recordings_dir() / time.strftime("session-%Y%m%d-%H%M%S.clmu") if record else None
        self.audio = QtAudio(hud, paths.data_dir(), voice=settings.voice, voice_name=settings.voice_name)
        self.session = LiveSession(source, config, lambda u: self.controller.post(u), self.out,
                                   paths.database_path(), audio_only=settings.audio_only,
                                   on_error=paths.append_crash_log)
        self.overlay = Overlay(settings)
        self.panel = ControlPanel(settings, self.audio.voice_status)
        self.controller = LiveController(self.session, self.overlay, self.panel, self.audio, settings, settings_path)
        self.controller.finished.connect(self._ended)
        self._finished = False

    def start(self) -> None:
        if not self.settings.audio_only:
            self.overlay.show()
        self.panel.show()
        self.session.start()

    def stop(self) -> None:
        self.controller.stop()

    @property
    def finished(self) -> bool:
        return self._finished

    def _ended(self) -> None:
        self.overlay.hide()
        self.panel.hide()

        def join() -> None:
            self.session.stop()
            self.session.join(10)
            self._finished = True
            self.done.emit()                          # queued to the GUI thread

        threading.Thread(target=join, name="live-join", daemon=True).start()
