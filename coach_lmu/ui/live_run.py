"""One live coaching run (HUD, live panel, audio, threads), used by the CLI and the main window."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal

from coach_lmu.live_pipeline import LiveSession
from coach_lmu.sources.base import TelemetrySource
from coach_lmu.storage import paths
from coach_lmu.strategy import saved
from coach_lmu.ui.audio import QtAudio
from coach_lmu.ui.gui_gc import ensure_gui_gc
from coach_lmu.ui.live_app import LiveController
from coach_lmu.ui.live_panel import LivePanel
from coach_lmu.ui.overlay import Overlay, OverlaySettings


class LiveRun(QObject):
    """``done`` is emitted once the session has ended and every thread has stopped."""

    done = Signal()

    def __init__(self, config: dict, source: TelemetrySource, settings: OverlaySettings,
                 settings_path: Path | None, record: bool = True, panel: LivePanel | None = None) -> None:
        super().__init__()
        ensure_gui_gc()
        self._joiner: threading.Thread | None = None
        paths.ensure_dirs()
        hud = config["hud"]
        hud["reaction_time_s"] = settings.reaction_time_s
        self.settings = settings
        self.out = paths.new_recording() if record else None
        self.audio = QtAudio(hud, paths.data_dir(), voice=settings.voice, voice_name=settings.voice_name,
                             beep_volume=settings.beep_volume, voice_volume=settings.voice_volume)
        self.session = LiveSession(source, config, lambda u: self.controller.post(u), self.out,
                                   paths.database_path(), audio_only=settings.audio_only,
                                   on_error=paths.append_crash_log,
                                   focus=lambda: settings.focus, top_n=lambda: settings.voice_corners, cues=settings.voice_cues, traffic=settings.traffic,
                                   follow=lambda: settings.reference != "self", rival_log=paths.append_rival_log,
                                   plan=saved()[0], wall_log=paths.append_wall_log)
        self.overlay = Overlay(settings)
        self.own_panel = panel is None                   # the command line has no main window
        self.panel = panel or LivePanel(settings)
        self.panel.begin(self.audio.voice_status)
        self.controller = LiveController(self.session, self.overlay, self.panel, self.audio, settings, settings_path)
        self.controller.finished.connect(self._ended)
        self._finished = False

    def start(self) -> None:
        if not self.settings.audio_only:
            self.overlay.show()
        if self.own_panel:
            self.panel.show()
        self.session.start()

    def stop(self) -> None:
        self.controller.stop()

    @property
    def finished(self) -> bool:
        return self._finished

    def _ended(self) -> None:
        self.overlay.close()
        self.controller.release_panel()
        if self.own_panel:
            self.panel.hide()

        def join() -> None:
            self.session.stop()
            self.session.join(10)
            self._finished = True
            self.done.emit()                          # queued to the GUI thread

        self._joiner = threading.Thread(target=join, name="live-join", daemon=True)
        self._joiner.start()

    def release(self) -> None:
        """After ``done``, on the GUI thread: the helper thread must not be the last owner of Qt objects."""
        if self._joiner is not None:
            self._joiner.join()
