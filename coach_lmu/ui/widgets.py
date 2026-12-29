"""Small building blocks shared by the pages of the main window."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QVBoxLayout, QWidget


def label(text: str = "", name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    lb.setTextFormat(Qt.TextFormat.PlainText)            # names come from the game: never as HTML
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    return lb


def restyle(w: QWidget, name: str) -> None:
    """Change the style name of a widget that is already shown."""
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

    def __init__(self, options: list[tuple[str, str]], value: str, on_change: Callable[[str], None]) -> None:
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = chip(text)
            self.group.addButton(b)
            self.buttons[key] = b
            b.clicked.connect(lambda _=False, k=key: on_change(k))
            lay.addWidget(b)
        lay.addStretch(1)
        self.set_value(value)

    def set_value(self, value: str) -> None:
        if value in self.buttons:
            self.buttons[value].setChecked(True)

    def value(self) -> str:
        return next(k for k, b in self.buttons.items() if b.isChecked())
