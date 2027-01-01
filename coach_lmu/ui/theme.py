"""Look of the desktop app: dark theme shared with the HUD, and the app icon (drawn, no image files)."""

from __future__ import annotations

import struct
from string import Template

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QImage, QPainter, QPalette, QPen, QPixmap, QPolygonF

# "Pit wall at night" (ADR-0027). One meaning per colour: gain, loss, warning, action, reference.
ACCENT = QColor("#ff9d3d")        # action: what to press or do now
GAIN = QColor("#4fdc97")
LOSS = QColor("#ff8a80")
REF = QColor("#8fcbff")           # the reference lap
WARN = QColor("#ffd257")
BG = QColor("#0f2a36")
SIDE = QColor("#0a1f29")          # rail, bars and wells: one step back
PANEL = QColor("#143443")
PANEL2 = QColor("#17394a")        # raised: one step forward
LINE = QColor("#2f5868")
ROAD = QColor("#3d6373")
KERB = QColor("#071820")
TEXT = QColor("#f1f6f7")
MUTED = QColor("#a9c2cb")
DIM = QColor("#8fabb6")
ON_ACCENT = QColor("#241100")

# Bahnschrift comes with Windows 10 and 11: road-sign letters, narrow numbers. The others are fallbacks.
FAMILIES = ("Bahnschrift SemiCondensed", "Bahnschrift", "Segoe UI")
FAMILY = FAMILIES[-1]             # chosen by apply_theme among the ones this PC has


def _style(family: str) -> str:
    names = {k: v.name() for k, v in globals().items() if isinstance(v, QColor)}
    return Template(_STYLE).substitute(names, FAMILY=family)


_STYLE = """
QWidget { font-family: "$FAMILY"; font-size: 16px; color: $TEXT; }
QMainWindow, QDialog, QStackedWidget, QScrollArea, #page { background: $BG; }
QScrollArea { border: none; }
QLabel { background: transparent; }
#side, #bar { background: $SIDE; }
#card { background: $PANEL; border-radius: 8px; }
#hero, #panel { background: $PANEL2; border-radius: 8px; }
#inner { background: $SIDE; border-radius: 6px; }
#advice { background: $SIDE; border-left: 4px solid $ACCENT; border-top-right-radius: 6px; border-bottom-right-radius: 6px; }
#huge { font-size: 64px; font-weight: 600; }
#title { font-size: 32px; font-weight: 600; }
#h1 { font-size: 28px; font-weight: 600; }
#h2 { font-size: 20px; font-weight: 600; }
#big { font-size: 34px; font-weight: 600; }
#biggain { font-size: 34px; font-weight: 600; color: $GAIN; }
#bigloss { font-size: 34px; font-weight: 600; color: $LOSS; }
#mid { font-size: 24px; font-weight: 600; }
#strong { font-weight: 600; }
#kicker { color: $MUTED; font-size: 14px; }
#muted { color: $MUTED; }
#gain { color: $GAIN; font-weight: 600; }
#loss { color: $LOSS; font-weight: 600; }
#ref { color: $REF; font-weight: 600; }
#accent { color: $ACCENT; font-weight: 600; }
#warn { color: $WARN; }
#midgain { font-size: 24px; font-weight: 600; color: $GAIN; }
#midref { font-size: 24px; font-weight: 600; color: $REF; }
#midloss { font-size: 24px; font-weight: 600; color: $LOSS; }
QPushButton { background: transparent; border: 1px solid $LINE; border-radius: 6px; padding: 8px 15px; font-weight: 500; }
QPushButton:hover { background: $PANEL2; border-color: $MUTED; }
QPushButton:focus { border-color: $ACCENT; }
QPushButton:disabled { color: $DIM; border-color: $PANEL2; }
QPushButton#primary { background: $ACCENT; color: $ON_ACCENT; border: 2px solid $ACCENT; font-size: 20px; font-weight: 700;
                      padding: 11px 24px; }
QPushButton#primary:hover { background: #ffb25f; }
QPushButton#primary:focus { border-color: $TEXT; }
QPushButton#primary:disabled { background: $PANEL2; border-color: $PANEL2; color: $DIM; }
QPushButton#update { background: $ACCENT; color: $ON_ACCENT; border: 2px solid $ACCENT; font-size: 14px; font-weight: 700;
                     padding: 7px 2px; }
QPushButton#update:focus { border-color: $TEXT; }
QPushButton#update:disabled { background: $PANEL2; border-color: $PANEL2; color: $DIM; }
QPushButton#small { color: $MUTED; padding: 2px 9px; font-size: 14px; }
QPushButton#chip { background: $SIDE; border: none; border-bottom: 3px solid $SIDE; border-radius: 4px; color: $MUTED;
                   padding: 7px 13px 5px 13px; }
QPushButton#chip:hover { color: $TEXT; }
QPushButton#chip:focus { border-bottom-color: $MUTED; }
QPushButton#chip:checked { background: $PANEL2; color: $TEXT; border-bottom-color: $ACCENT; }
QPushButton#chip:checked:focus { border-bottom-color: $TEXT; }
QPushButton#corner { background: transparent; border: none; border-radius: 4px; }
QPushButton#corner:hover { background: $PANEL; }
QPushButton#corner:checked { background: $PANEL2; }
QComboBox { background: $SIDE; border: 1px solid $LINE; border-radius: 6px; padding: 7px 12px; }
QComboBox:focus { border-color: $ACCENT; }
QDoubleSpinBox, QLineEdit { background: $SIDE; border: 1px solid $LINE; border-radius: 6px; padding: 6px 10px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: $SIDE; border: 1px solid $LINE; selection-background-color: $LINE; }
QTableWidget { background: transparent; border: none; gridline-color: transparent; outline: none; }
QTableWidget::item { border-bottom: 1px solid $LINE; padding: 7px 8px; }
QTableWidget::item:selected { background: $LINE; color: $TEXT; }
QHeaderView { background: transparent; }
QHeaderView::section { background: transparent; color: $MUTED; border: none; border-bottom: 1px solid $LINE; padding: 7px 8px; }
QSlider { min-height: 22px; }
QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: $SIDE; }
QSlider::sub-page:horizontal { height: 6px; border-radius: 3px; background: $ACCENT; }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; background: $TEXT; }
QPlainTextEdit { background: $SIDE; border: 1px solid $LINE; border-radius: 6px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: $LINE; border-radius: 5px; min-width: 30px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: $LINE; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; width: 0; }
"""


def px_font(size: float, weight: int | bool = 400) -> QFont:
    """The app's letters in a painted widget; ``True`` is the same as 600."""
    f = QFont(FAMILY)
    f.setPixelSize(max(1, round(size)))
    f.setWeight(QFont.Weight(600 if weight is True else 400 if weight is False else weight))
    return f


# Icons on a 24 x 24 grid, drawn: ("line", points...), ("arc", x, y, w, h, start, span), ("rect", x, y, w, h).
ICONS: dict[str, tuple] = {
    "track": (("line", (4, 19), (4, 11)), ("arc", 4, 4, 14, 14, 90, 90), ("line", (11, 4), (15, 4)), ("arc", 11, 4, 8, 8, -90, 180),
              ("arc", 10, 12, 8, 8, 90, 90), ("line", (15, 12), (14, 12)), ("line", (10, 16), (10, 19))),
    "engineer": (("arc", 4, 5, 16, 16, 0, 180), ("rect", 3, 13, 4, 6), ("rect", 17, 13, 4, 6)),
    "strategy": (("rect", 3, 6, 9, 5), ("rect", 14.5, 6, 6.5, 5), ("rect", 3, 14, 5, 5), ("rect", 10.5, 14, 10.5, 5)),
    "analysis": (("line", (3, 18), (8, 8), (12, 14), (16, 5), (21, 18)),),
    "progress": (("line", (4, 4), (4, 19), (20, 19)), ("line", (7.5, 15), (11, 11), (14, 13), (19, 6))),
    "setup": (("line", (6, 4), (6, 20)), ("line", (12, 4), (12, 20)), ("line", (18, 4), (18, 20)), ("line", (3.5, 9), (8.5, 9)),
              ("line", (9.5, 15), (14.5, 15)), ("line", (15.5, 7.5), (20.5, 7.5))),
    "sessions": (("line", (4, 6), (20, 6)), ("line", (4, 12), (20, 12)), ("line", (4, 18), (14, 18))),
    "settings": (("arc", 8.5, 8.5, 7, 7, 0, 360), ("line", (12, 3), (12, 5.5)), ("line", (12, 18.5), (12, 21)), ("line", (3, 12), (5.5, 12)),
                 ("line", (18.5, 12), (21, 12)), ("line", (5.6, 5.6), (7.4, 7.4)), ("line", (16.6, 16.6), (18.4, 18.4)),
                 ("line", (18.4, 5.6), (16.6, 7.4)), ("line", (7.4, 16.6), (5.6, 18.4))),
}


def draw_glyph(p: QPainter, name: str, box: QRectF, color: QColor) -> None:
    p.save()
    p.translate(box.topLeft())
    p.scale(box.width() / 24, box.height() / 24)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(color, 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    for kind, *a in ICONS[name]:
        if kind == "line":
            p.drawPolyline(QPolygonF([QPointF(*q) for q in a]))
        elif kind == "arc":
            p.drawArc(QRectF(*a[:4]), round(a[4] * 16), round(a[5] * 16))
        else:
            p.drawRect(QRectF(*a))
    p.restore()


def draw_icon(size: int) -> QImage:
    """A dark rounded tile with a white corner (an arc) and an orange braking marker."""
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(0)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    m = size * 0.03
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(BG)
    p.drawRoundedRect(QRectF(m, m, size - 2 * m, size - 2 * m), size * 0.22, size * 0.22)
    arc = QRectF(size * 0.25, size * 0.25, size * 0.5, size * 0.5)
    pen = QPen(TEXT, max(1.5, size * 0.11), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.drawArc(arc, 120 * 16, 270 * 16)               # Qt angles: 1/16 degree, counter-clockwise
    pen.setColor(ACCENT)
    p.setPen(pen)
    p.drawArc(arc, 75 * 16, 30 * 16)                 # where the corner starts: the braking point
    p.end()
    return img


def app_icon() -> QIcon:
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(QPixmap.fromImage(draw_icon(s)))
    return icon


def ico_bytes(sizes: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)) -> bytes:
    """Windows .ico with PNG-compressed images (supported since Windows Vista)."""
    pngs = []
    for s in sizes:
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        draw_icon(s).save(buf, "PNG")
        pngs.append((s, bytes(buf.data())))
    out = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    data = b""
    for s, png in pngs:
        side = 0 if s >= 256 else s                  # 0 means 256 in the ICO directory
        out += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(png), offset + len(data))
        data += png
    return out + data


def apply_theme(app) -> None:
    global FAMILY
    there = set(QFontDatabase.families())
    FAMILY = next((f for f in FAMILIES if f in there), FAMILIES[-1])
    app.setStyle("Fusion")
    pal = QPalette()
    for role, color in ((QPalette.ColorRole.Window, BG), (QPalette.ColorRole.Base, PANEL2),
                        (QPalette.ColorRole.AlternateBase, PANEL), (QPalette.ColorRole.Button, PANEL),
                        (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.WindowText, TEXT),
                        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, ACCENT),
                        (QPalette.ColorRole.HighlightedText, ON_ACCENT),
                        (QPalette.ColorRole.ToolTipBase, PANEL), (QPalette.ColorRole.ToolTipText, TEXT),
                        (QPalette.ColorRole.PlaceholderText, MUTED)):
        pal.setColor(role, color)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, MUTED)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, MUTED)
    app.setPalette(pal)
    app.setStyleSheet(_style(FAMILY))
    app.setWindowIcon(app_icon())
