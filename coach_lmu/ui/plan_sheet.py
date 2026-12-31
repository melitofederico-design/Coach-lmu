"""The endurance plan on one sheet for the whole team: a picture for the chat, a PDF to print."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSize, Qt
from PySide6.QtGui import QImage, QPageLayout, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from coach_lmu.coaching import strategy_it as T
from coach_lmu.core.strategy import Plan, Race, parse_drivers
from coach_lmu.ui.theme import BG
from coach_lmu.ui.widgets import card, label

WIDTH, SCALE = 1240, 2


def _grid(head: tuple[str, ...], rows: list[tuple[str, ...]], wide: int) -> QGridLayout:
    g = QGridLayout()
    g.setHorizontalSpacing(26)
    g.setVerticalSpacing(9)
    for k, text in enumerate(head):
        g.addWidget(label(text, "muted"), 0, k)
    for i, row in enumerate(rows, 1):
        for k, text in enumerate(row):
            g.addWidget(label(text), i, k)
    g.setColumnStretch(wide, 1)
    return g


class PlanSheet(QWidget):
    def __init__(self, name: str, r: Race, p: Plan, rain: str) -> None:
        from coach_lmu.ui.strategy_page import StintChart
        super().__init__()
        self.setObjectName("page")
        self.setFixedWidth(WIDTH)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(36, 28, 36, 30)
        lay.setSpacing(14)
        lay.addWidget(label("Piano gara", "h1"))
        when = f"{T.num(r.hours)} ore" + (f", partenza alle {T.clock(0, r.start)}" if T.clock(0, r.start) != T.clock(0) else "")
        lay.addWidget(label(f"{name}\n{when}" if name else when, "muted"))
        lay.addWidget(label(f"{p.laps} giri, {T.stops(p.stops)}", "big"))
        chart = StintChart()
        chart.set_plans(r, [("Turni e soste", p)])
        lay.addWidget(chart)

        c, cl = card(margins=(22, 16, 22, 18), spacing=10)
        cl.addWidget(label("Stint per stint", "h2"))
        cl.addLayout(_grid(T.COLUMNS, T.rows(r, p), 1))
        lay.addWidget(c)

        row = QHBoxLayout()
        row.setSpacing(14)
        c, cl = card(margins=(22, 16, 22, 18), spacing=10)
        cl.addWidget(label("Piloti", "h2"))
        cl.addLayout(_grid(T.DRIVER_COLUMNS, T.driver_rows(r, p), 0))
        cl.addStretch(1)
        row.addWidget(c, 3)
        c, cl = card(margins=(22, 16, 22, 18), spacing=10)
        cl.addWidget(label("Da ricordare", "h2"))
        for text in (T.stop_order(r), rain, T.SAFETY_CAR):
            if text:
                cl.addWidget(label(text, wrap=True))
        cl.addStretch(1)
        row.addWidget(c, 2)
        lay.addLayout(row)

    def image(self) -> QImage:
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.show()                                          # laid out like on the screen, without being on it
        self.setFixedHeight(max(self.layout().heightForWidth(WIDTH), self.layout().sizeHint().height()))
        self.layout().activate()
        img = QImage(QSize(self.width(), self.height()) * SCALE, QImage.Format.Format_RGB32)
        img.setDevicePixelRatio(SCALE)
        img.fill(BG)
        self.render(img)
        self.hide()
        return img


def save(img: QImage, path: str) -> None:
    """PNG, or PDF on one page as tall as the plan. OSError when it cannot be written."""
    if Path(path).suffix.lower() != ".pdf":
        if not img.save(path, "PNG"):
            raise OSError(None, "la cartella non accetta il file", path)
        return
    with open(path, "ab"):                                   # QPdfWriter does not say why it fails
        pass
    w = QPdfWriter(path)
    wide = 297.0
    w.setPageSize(QPageSize(QRectF(0, 0, wide, wide * img.height() / img.width()).size(), QPageSize.Unit.Millimeter))
    w.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Millimeter)
    w.setTitle("Piano gara")
    w.setCreator("Coach LMU")
    p = QPainter(w)
    p.drawImage(QRectF(0, 0, w.width(), w.height()), img)
    p.end()
