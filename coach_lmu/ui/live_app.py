"""Qt glue for ``coach-lmu live``: LiveSession -> signal -> overlay/audio on the GUI thread."""

from __future__ import annotations

import time
from collections import deque
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer, Signal

from coach_lmu.live_pipeline import LiveSession, LiveUpdate
from coach_lmu.sources.base import SourceState

STATE_TEXT = {
    SourceState.CONNECTING: "In attesa di LMU (gioco chiuso o memoria condivisa non attiva)",
    SourceState.DISCONNECTED: "LMU chiuso: in attesa che riparta",
    SourceState.CONNECTED: "Collegato a LMU",
    SourceState.STALE: "LMU in pausa o nei menu",
    SourceState.ENDED: "Sessione terminata",
    SourceState.ERROR: "Errore della sorgente",
}


class Bridge(QObject):
    update = Signal(object)


class LiveController(QObject):
    """Owns the overlay, the panel and the audio; receives updates on the GUI thread."""

    finished = Signal()

    def __init__(self, session: LiveSession, overlay, panel, audio, settings, settings_path: Path | None) -> None:
        super().__init__()
        self.session, self.overlay, self.panel, self.audio = session, overlay, panel, audio
        self.settings, self.settings_path = settings, settings_path
        self.bridge = Bridge()
        self.bridge.update.connect(self.on_update, Qt.ConnectionType.QueuedConnection)
        self.hud_latency_ns: deque[int] = deque(maxlen=100_000)
        self.beeps = 0
        self.late = 0                                    # beeps and sentences left out because their moment had passed
        self._drawn_at = 0.0
        self.spoken: list[str] = []
        self._ended = False
        self._wall = None
        self._ref_text = self._progress = self._alert = ""
        if panel is not None:
            panel.lock_changed.connect(overlay.set_locked)
            panel.settings_changed.connect(self.on_settings)
            panel.stop_requested.connect(self.stop)
        if overlay is not None:
            overlay.moved.connect(self.save_settings)
        self._lat_timer = QTimer(self)
        self._lat_timer.timeout.connect(self._show_latency)
        self._lat_timer.start(1000)
        self.on_settings()

    # called on the live thread: only emit
    def post(self, u: LiveUpdate) -> None:
        self.bridge.update.emit(u)

    def on_update(self, u: LiveUpdate) -> None:
        if u.alert:                                      # also after the end: the last laps may be missing
            self._alert = u.alert
            if self.panel is not None:
                self.panel.status.setText(u.alert)
        if self._ended:
            return                                       # late updates: the HUD may already be closed
        hud = self.session.cfg["hud"]
        age = (time.perf_counter_ns() - u.born_ns) / 1e9 if u.born_ns else 0.0      # the window may have been frozen
        for b in u.beeps:
            if age > hud["late_beep_s"]:
                self.late += 1
                continue
            self.audio.beep(b.kind)
            self.beeps += 1
        if self.settings.voice:
            for say in u.says:
                if age > hud["late_say_s"]:
                    self.late += 1
                    self.session.worker.give_back(say)
                    continue
                self.audio.say(say.text)
                self.spoken.append(say.text)
        if u.reference and self.panel is not None:
            self.panel.reference.setText(u.reference)
            self._ref_text = u.reference
        if u.progress and self.panel is not None:
            self.panel.progress.setText(u.progress)
            self._progress = u.progress
        if (u.reference or u.progress or u.alert) and self.overlay is not None:
            self.overlay.set_status(self._where())
        if u.live_ref is not None and self.overlay is not None:
            self.overlay.set_reference(u.live_ref)
        if u.tyres is not None and self.overlay is not None:
            self.overlay.set_tyres(u.tyres)
        if u.race is not None and self.overlay is not None:
            self.overlay.set_race(u.race)
        if u.race is not None and u.wall != self._wall:
            self._wall = u.wall
            if self.overlay is not None:
                self.overlay.set_wall(u.wall)
            if self.panel is not None:
                self.panel.set_wall(u.wall if self.settings.wall_on else None)
        if u.status is not None:
            text = STATE_TEXT.get(u.status.state, u.status.state.value)
            if u.status.message:
                text += f" · {u.status.message}"
            if self.panel is not None:
                self.panel.status.setText(" · ".join(t for t in (self._alert, text) if t))
            if self.overlay is not None:
                driving = u.status.state == SourceState.CONNECTED and self._where()
                self.overlay.set_status(driving or text)
            if u.status.state in (SourceState.ENDED, SourceState.ERROR):
                self._end()
        if u.state is not None:
            if self.overlay is not None and not self.settings.audio_only:
                now = time.perf_counter()
                if age <= hud["hud_catch_up_s"] or now - self._drawn_at >= hud["hud_catch_up_s"]:
                    self._drawn_at = now
                    self.overlay.show_state(u.state)
            if u.state.host_ns:
                self.hud_latency_ns.append(time.perf_counter_ns() - u.state.host_ns)
        if self.panel is not None:
            self.panel.show_live(u)

    def _where(self) -> str:
        return self._alert or " · ".join(t for t in (self._progress, self._ref_text) if t)

    def latency_ms(self) -> dict:
        if not self.hud_latency_ns:
            return {}
        a = np.array(self.hud_latency_ns) / 1e6
        return {"n": len(a), "p50": float(np.percentile(a, 50)), "p99": float(np.percentile(a, 99)),
                "max": float(a.max())}

    def _show_latency(self) -> None:
        lat = self.latency_ms()
        if lat and self.panel is not None:
            self.panel.latency.setText(f"Latenza campione→HUD: mediana {lat['p50']:.1f} ms, "
                                       f"99% sotto {lat['p99']:.1f} ms"
                                       + (f" · segnali scartati perché in ritardo: {self.late}" if self.late else ""))

    def on_settings(self) -> None:
        if self._ended:
            return
        s = self.settings
        if self.overlay is not None:
            self.overlay.apply_settings()
            self.overlay.setVisible(not s.audio_only)
        if s.voice:
            self.audio.start_voice(s.voice_name)             # it may have been off when the coach started
        self.audio.set_volumes(s.beep_volume, s.voice_volume)
        self.session.worker.coach.audio_only = s.audio_only
        self.session.worker.coach.cues = s.voice_cues
        self.session.worker.coach.after, self.session.worker.coach.sentences = s.voice_after, s.voice_sentences
        self.session.worker.race_coach.mode = s.traffic
        self.session.worker.wall_voice = s.pit_wall
        if self.panel is not None:
            self.panel.set_wall(self._wall if s.wall_on else None)
        self.session.worker.tracker.hud["reaction_time_s"] = s.reaction_time_s
        tracker = self.session.worker.tracker
        tracker.beep_kinds = frozenset(k for k, on in (("brake", s.beep_brake), ("gas", s.beep_gas)) if on)
        tracker.beep_where, tracker.beep_custom = s.beep_where, dict(s.beep_corners)
        self.save_settings()

    def save_settings(self) -> None:
        if self.settings_path is not None:
            self.settings.save(self.settings_path)

    def release_panel(self) -> None:
        """The main window reuses its panel for the next run: this one must no longer hear it."""
        if self.panel is not None:
            self.panel.lock_changed.disconnect(self.overlay.set_locked)
            self.panel.settings_changed.disconnect(self.on_settings)
            self.panel.stop_requested.disconnect(self.stop)
            self.panel = None

    def stop(self) -> None:
        self.session.stop()
        self._end()

    def _end(self) -> None:
        if not self._ended:
            self._ended = True
            QTimer.singleShot(0, self.finished.emit)
