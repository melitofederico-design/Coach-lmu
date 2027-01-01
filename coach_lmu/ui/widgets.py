"""Small building blocks shared by the pages of the main window."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from coach_lmu.ui.theme import ACCENT, LINE, MUTED, ON_ACCENT, PANEL2, SIDE, TEXT, draw_glyph, px_font


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setTextFormat(Qt.TextFormat.PlainText)            # names come from the game: never as HTML
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def restyle(w: QWidget, name: str) -> None:
    """Change the style name of a widget that is already shown."""
    if w.objectName() == name:
        return
    w.setObjectName(name)
    w.style().unpolish(w)
    w.style().polish(w)


def card(name: str = "card", margins: tuple[int, int, int, int] = (18, 14, 18, 16), spacing: int = 6
         ) -> tuple[QFrame, QVBoxLayout]:
    f = QFrame()
    f.setObjectName(name)
    lay = QVBoxLayout(f)
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return f, lay


def clear(lay: QLayout) -> None:
    while lay.count():
        item = lay.takeAt(0)
        if item.widget() is not None:
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout() is not None:
            clear(item.layout())


def chip(text: str, checked: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("chip")
    b.setCheckable(True)
    b.setChecked(checked)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class ChipChoice(QWidget):
    """A row of chips where exactly one is on."""

    def __init__(self, options: list[tuple[str, str]], value: str, on_change: Callable[[str], None],
                 columns: int = 0) -> None:
        super().__init__()
        lay = QGridLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        columns = columns or len(options)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for i, (key, text) in enumerate(options):
            b = chip(text)
            self.group.addButton(b)
            self.buttons[key] = b
            b.clicked.connect(lambda _=False, k=key: on_change(k))
            lay.addWidget(b, i // columns, i % columns)
        lay.setColumnStretch(columns, 1)
        self.set_value(value)

    def set_value(self, value: str) -> None:
        if value in self.buttons:
            self.buttons[value].setChecked(True)

    def value(self) -> str:
        return next(k for k, b in self.buttons.items() if b.isChecked())


class ManyChoice(QWidget):
    """A row of chips where more than one can be on. The first one means "no choice" and is on alone."""

    def __init__(self, options: list[tuple[str, str]], value: str, on_change: Callable[[str], None], width: int = 0) -> None:
        """``width``: go to a new row when the chips do not fit in it."""
        super().__init__()
        rows = QVBoxLayout(self)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(4)
        lay, used = None, 0
        self.none, self.on_change = options[0][0], on_change
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = chip(text)
            b.clicked.connect(lambda _=False, k=key: self._clicked(k))
            self.buttons[key] = b
            b.ensurePolished()
            need = b.sizeHint().width() + 4
            if lay is None or width and used + need > width:
                lay, used = QHBoxLayout(), 0
                lay.setSpacing(4)
                rows.addLayout(lay)
            lay.addWidget(b)
            used += need
        for i in range(rows.count()):
            rows.itemAt(i).layout().addStretch(1)
        self.set_value(value)

    def _clicked(self, key: str) -> None:
        self.set_value(self.none if key == self.none else self.value())
        self.on_change(self.value())

    def set_value(self, value: str) -> None:
        on = [k for k in value.split(",") if k in self.buttons and k != self.none] or [self.none]
        for k, b in self.buttons.items():
            b.setChecked(k in on)

    def value(self) -> str:
        """The keys that are on, with commas."""
        return ",".join(k for k, b in self.buttons.items() if b.isChecked() and k != self.none) or self.none


class Switch(QPushButton):
    """A line with its name and an on/off switch."""

    def __init__(self, text: str, on: bool = False) -> None:
        super().__init__(text)
        self.setObjectName("switch")
        self.setCheckable(True)
        self.setChecked(on)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(29)

    def sizeHint(self) -> QSize:
        return QSize(QFontMetrics(px_font(16, 500)).horizontalAdvance(self.text()) + 48, 29)

    minimumSizeHint = sizeHint

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(0.45)
        on, w, h = self.isChecked(), self.width(), self.height()
        p.setPen(TEXT if on or self.underMouse() else MUTED)
        p.setFont(px_font(16, 500))
        p.drawText(QRectF(0, 0, w - 40, h), Qt.AlignmentFlag.AlignVCenter, self.text())
        r = QRectF(w - 36, h / 2 - 9, 34, 18)
        p.setPen(QPen(TEXT if self.hasFocus() else ACCENT if on else LINE, 1.5))
        p.setBrush(ACCENT if on else SIDE)
        p.drawRoundedRect(r, 9, 9)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(ON_ACCENT if on else MUTED)
        p.drawEllipse(QPointF(r.right() - 9 if on else r.left() + 9, r.center().y()), 5.5, 5.5)
        p.end()


class NavButton(QPushButton):
    """A page of the app in the side rail: icon over name."""

    def __init__(self, icon: str, text: str) -> None:
        super().__init__(text)
        self.icon_name = icon
        self.by_key = False                              # the frame is for who moves with the keyboard
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(46)
        self.setMaximumHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def focusInEvent(self, e) -> None:
        self.by_key = e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(e)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, on = self.width(), self.height(), self.isChecked()
        if on or self.underMouse():
            p.fillRect(self.rect(), PANEL2)
        if on:
            p.fillRect(QRectF(0, 0, 4, h), ACCENT)
        if self.hasFocus() and self.by_key:
            p.setPen(QPen(MUTED, 1))
            p.drawRect(QRectF(5.5, 1.5, w - 8, h - 4))
        color = TEXT if on else MUTED
        top = (h - 42) / 2
        draw_glyph(p, self.icon_name, QRectF(w / 2 - 11, top, 22, 22), color)
        p.setPen(color)
        p.setFont(px_font(14, 500))
        p.drawText(QRectF(0, top + 24, w, 18), Qt.AlignmentFlag.AlignCenter, self.text())
        p.end()
