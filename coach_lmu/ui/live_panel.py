"""What the app shows while the coach is running: connection, reference, HUD lock, stop button."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coach_lmu.coaching import pitwall_it
from coach_lmu.ui.overlay import FULLSCREEN_NOTE, OverlaySettings
from coach_lmu.ui.widgets import card, chip, label


class LivePanel(QWidget):
    """A page of the main window; a window of its own for ``coach-lmu live``."""

    lock_changed = Signal(bool)
    settings_changed = Signal()
    stop_requested = Signal()

    def __init__(self, settings: OverlaySettings, voice_status: str = "") -> None:
        super().__init__(None)
        self.setWindowTitle("Coach LMU")
        self.setObjectName("page")
        self.settings = settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        box, lay = card("hero", (24, 22, 24, 22), 10)
        lay.addWidget(label("Coach in corso", "kicker"))
        self.status = label("In attesa di LMU…", "h1", wrap=True)
        self.reference = label("Riferimento: in attesa", "h2", wrap=True)
        self.progress = label("", "h2", wrap=True)
        self.wall = label("", wrap=True)
        self.wall.hide()
        self.voice_label = label("", "muted", wrap=True)
        self.latency = label("", "muted")
        for w in (self.status, self.progress, self.wall, self.reference, self.voice_label, self.latency):
            lay.addWidget(w)
        row = QHBoxLayout()
        stop = QPushButton("■  Termina sessione e analizza")
        stop.setObjectName("primary")
        stop.clicked.connect(self.stop_requested.emit)
        self.unlock = chip("Sposta gli elementi dell'HUD")
        self.unlock.toggled.connect(lambda on: self.lock_changed.emit(not on))
        self.audio_only = chip("Solo audio (VR)", settings.audio_only)
        self.audio_only.toggled.connect(self._changed)
        for w in (stop, self.unlock, self.audio_only):
            row.addWidget(w)
        row.addStretch(1)
        lay.addSpacing(8)
        lay.addLayout(row)
        lay.addWidget(label(FULLSCREEN_NOTE, "warn", wrap=True))
        outer.addWidget(box)
        outer.addStretch(1)
        self.begin(voice_status)
        self.resize(720, 330)

    def begin(self, voice_status: str) -> None:
        self.status.setText("In attesa di LMU…")
        self.reference.setText("Riferimento: in attesa")
        self.progress.setText("")
        self.set_wall(None)
        self.voice_label.setText(f"Voce: {voice_status}" if self.settings.voice else "Voce spenta")
        self.latency.setText("")
        self.unlock.setChecked(False)
        self.sync()

    def set_wall(self, call) -> None:
        text = pitwall_it.panel(call)
        self.wall.setText(text)
        self.wall.setVisible(bool(text))

    def show_live(self, u) -> None:
        """Nothing more to show here: see ``track_page.LiveView``."""

    def sync(self) -> None:
        self.audio_only.blockSignals(True)
        self.audio_only.setChecked(self.settings.audio_only)
        self.audio_only.blockSignals(False)

    def _changed(self, *_args) -> None:
        self.settings.audio_only = self.audio_only.isChecked()
        self.settings_changed.emit()

    def closeEvent(self, event) -> None:
        self.stop_requested.emit()                       # closing the window ends the session
        super().closeEvent(event)
