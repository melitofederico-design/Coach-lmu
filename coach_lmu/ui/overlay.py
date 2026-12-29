"""HUD overlay and control panel (PySide6). Italian UI text.

The overlay is a frameless, translucent, always-on-top tool window that
ignores the mouse (click-through) unless unlocked from the control panel to
drag it. It is visible over the game only in borderless-window mode:
exclusive fullscreen hides every other window (the panel says so).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from PySide6.QtCore import QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPushButton, QSlider, QVBoxLayout,
                               QWidget)

from coach_lmu.core.live import HudState

BASE_W, BASE_H = 380, 190
DELTA_RANGE_S = 1.0
COLORS = {"green": QColor(46, 160, 67), "yellow": QColor(210, 160, 20), "red": QColor(200, 50, 50)}
FULLSCREEN_NOTE = ("L'overlay si vede solo con LMU in «finestra senza bordi»: "
                   "lo schermo intero esclusivo lo nasconde (il segnale acustico funziona comunque).")


@dataclass
class OverlaySettings:
    x: int = 60
    y: int = 60
    opacity: float = 0.85
    scale: float = 1.0
    voice: bool = True
    audio_only: bool = False
    reaction_time_s: float = 0.2
    voice_name: str = ""             # "engine/name"; empty: the most natural Italian voice

    @staticmethod
    def load(path: Path, defaults: "OverlaySettings") -> "OverlaySettings":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return OverlaySettings(**{k: type(getattr(defaults, k))(v) for k, v in data.items()
                                      if hasattr(defaults, k)})
        except (OSError, ValueError, TypeError):
            return defaults

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=1), encoding="utf-8")


def fmt_delta(delta: float | None) -> str:
    if delta is None:
        return "–"
    return f"{'+' if delta >= 0 else '−'}{abs(delta):.2f}"


class Overlay(QWidget):
    moved = Signal(int, int)

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__(None)
        self.setWindowTitle("Coach LMU HUD")
        self.settings = settings
        self.state: HudState | None = None
        self.status_text = "In attesa di LMU…"
        self.locked = True
        self._drag: QPoint | None = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self._apply_flags()
        self.apply_settings()

    # -- window behaviour ------------------------------------------------------
    def _apply_flags(self) -> None:
        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                 | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        if self.locked:
            flags |= Qt.WindowType.WindowTransparentForInput
        visible = self.isVisible()
        # the attribute first: on a window Qt mirrors it into WindowTransparentForInput
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, self.locked)
        self.setWindowFlags(flags)
        if visible:
            self.show()

    def set_locked(self, locked: bool) -> None:
        self.locked = locked
        self._apply_flags()
        self.update()

    def apply_settings(self) -> None:
        s = self.settings
        self.setWindowOpacity(max(0.2, min(1.0, s.opacity)))
        self.resize(int(BASE_W * s.scale), int(BASE_H * s.scale))
        self.move(s.x, s.y)
        self.update()

    def mousePressEvent(self, e) -> None:
        if not self.locked and e.button() == Qt.MouseButton.LeftButton:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e) -> None:
        if self._drag is not None:
            p = e.globalPosition().toPoint() - self._drag
            self.move(p)
            self.settings.x, self.settings.y = p.x(), p.y()

    def mouseReleaseEvent(self, e) -> None:
        if self._drag is not None:
            self._drag = None
            self.moved.emit(self.settings.x, self.settings.y)

    # -- content ---------------------------------------------------------------
    def show_state(self, state: HudState) -> None:
        self.state = state
        self.update()

    def set_status(self, text: str) -> None:
        self.status_text = text
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        sc = self.settings.scale
        p.scale(sc, sc)
        w, h = BASE_W, BASE_H
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(15, 17, 22, 200))
        p.drawRoundedRect(QRectF(0, 0, w, h), 10, 10)
        if not self.locked:
            p.setPen(QPen(QColor(255, 200, 0), 2, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 10, 10)
        st = self.state
        white, grey = QColor(240, 240, 240), QColor(160, 165, 175)

        # delta bar
        bar = QRectF(14, 12, w - 28, 18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(50, 54, 62))
        p.drawRoundedRect(bar, 4, 4)
        delta = st.delta if st else None
        if delta is not None:
            frac = max(-1.0, min(1.0, delta / DELTA_RANGE_S))
            mid = bar.center().x()
            width = abs(frac) * bar.width() / 2
            p.setBrush(COLORS["red"] if delta > 0 else COLORS["green"])
            p.drawRect(QRectF(mid, bar.top(), width, bar.height()) if delta > 0
                       else QRectF(mid - width, bar.top(), width, bar.height()))
        p.setBrush(white)
        p.drawRect(QRectF(bar.center().x() - 1, bar.top() - 3, 2, bar.height() + 6))
        p.setPen(white)
        p.setFont(QFont("Segoe UI", 20, QFont.Weight.Bold))
        p.drawText(QRectF(14, 32, 150, 34), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fmt_delta(delta))
        p.setFont(QFont("Segoe UI", 9))
        p.setPen(grey)
        p.drawText(QRectF(14, 64, 150, 14), Qt.AlignmentFlag.AlignLeft, "delta sul riferimento")

        # next corner + braking countdown
        x0 = 170
        if st is not None and st.next_corner is not None:
            p.setPen(white)
            p.setFont(QFont("Segoe UI", 13, QFont.Weight.Bold))
            p.drawText(QRectF(x0, 32, w - x0 - 14, 22), Qt.AlignmentFlag.AlignLeft, st.next_corner)
            p.setFont(QFont("Segoe UI", 11))
            dist = f"staccata tra {st.to_brake_m:.0f} m" if st.to_brake_m is not None else ""
            p.drawText(QRectF(x0, 54, w - x0 - 14, 18), Qt.AlignmentFlag.AlignLeft, dist)
            tgt = []
            if st.target_vmin_kmh:
                tgt.append(f"Vmin {st.target_vmin_kmh:.0f} km/h")
            if st.target_gear:
                tgt.append(f"{st.target_gear}ª")
            p.setPen(grey)
            p.drawText(QRectF(x0, 72, w - x0 - 14, 18), Qt.AlignmentFlag.AlignLeft, " · ".join(tgt))
        cd = QRectF(14, 96, w - 28, 12)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(50, 54, 62))
        p.drawRoundedRect(cd, 3, 3)
        if st is not None and st.countdown is not None:
            p.setBrush(QColor(255, 140, 0) if st.countdown < 0.25 else QColor(240, 240, 240))
            p.drawRoundedRect(QRectF(cd.left(), cd.top(), cd.width() * st.countdown, cd.height()), 3, 3)

        # post-corner flash
        if st is not None and st.flash is not None:
            p.setBrush(COLORS.get(st.flash.color, COLORS["yellow"]))
            p.drawRoundedRect(QRectF(14, 116, w - 28, 34), 6, 6)
            p.setPen(white)
            p.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
            p.drawText(QRectF(14, 116, w - 28, 34), Qt.AlignmentFlag.AlignCenter, st.flash.text)

        p.setPen(grey)
        p.setFont(QFont("Segoe UI", 8))
        status = self.status_text if self.locked else "Trascina per spostare, poi «Blocca overlay»"
        p.drawText(QRectF(14, 158, w - 28, 26), Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap, status)
        p.end()


class ControlPanel(QWidget):
    """Normal window: state, settings, fullscreen note, stop button."""

    lock_changed = Signal(bool)
    settings_changed = Signal()
    stop_requested = Signal()

    def __init__(self, settings: OverlaySettings, voice_status: str) -> None:
        super().__init__(None)
        self.setWindowTitle("Coach LMU")
        self.settings = settings
        lay = QVBoxLayout(self)
        self.status = QLabel("In attesa di LMU…")
        self.reference = QLabel("Riferimento: in attesa")
        self.voice_label = QLabel(f"Voce: {voice_status}")
        self.latency = QLabel("Latenza HUD: –")
        for lb in (self.status, self.reference, self.voice_label, self.latency):
            lb.setWordWrap(True)
            lay.addWidget(lb)
        self.unlock = QCheckBox("Sposta overlay (sblocca il trascinamento)")
        self.unlock.toggled.connect(lambda on: self.lock_changed.emit(not on))
        lay.addWidget(self.unlock)
        self.opacity = self._slider(lay, "Opacità", 20, 100, int(settings.opacity * 100))
        self.scale = self._slider(lay, "Dimensione", 60, 200, int(settings.scale * 100))
        self.voice = QCheckBox("Consigli vocali")
        self.voice.setChecked(settings.voice)
        self.voice.toggled.connect(self._changed)
        lay.addWidget(self.voice)
        self.audio_only = QCheckBox("Solo audio (VR): nasconde l'overlay")
        self.audio_only.setChecked(settings.audio_only)
        self.audio_only.toggled.connect(self._changed)
        lay.addWidget(self.audio_only)
        note = QLabel(FULLSCREEN_NOTE)
        note.setWordWrap(True)
        note.setStyleSheet("color: #a06000")
        lay.addWidget(note)
        stop = QPushButton("Termina sessione e analizza")
        stop.clicked.connect(self.stop_requested.emit)
        lay.addWidget(stop)
        self.resize(420, 360)

    def closeEvent(self, event) -> None:
        self.stop_requested.emit()                       # closing the panel ends the session
        super().closeEvent(event)

    def _slider(self, lay, label: str, lo: int, hi: int, value: int) -> QSlider:
        row = QHBoxLayout()
        row.addWidget(QLabel(label))
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(lo, hi)
        s.setValue(max(lo, min(hi, value)))
        s.valueChanged.connect(self._changed)
        row.addWidget(s)
        lay.addLayout(row)
        return s

    def _changed(self, *_args) -> None:
        s = self.settings
        s.opacity = self.opacity.value() / 100
        s.scale = self.scale.value() / 100
        s.voice = self.voice.isChecked()
        s.audio_only = self.audio_only.isChecked()
        self.settings_changed.emit()
