"""Look of the desktop app: dark theme shared with the HUD, and the app icon (drawn, no image files)."""

from __future__ import annotations

import struct

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPalette, QPen, QPixmap

ACCENT = QColor(255, 138, 31)
GAIN = QColor(47, 212, 123)
LOSS = QColor(255, 77, 94)
REF = QColor(90, 169, 255)
WARN = QColor(255, 201, 74)
BG = QColor(11, 13, 17)
SIDE = QColor(14, 17, 22)
PANEL = QColor(20, 24, 32)
PANEL2 = QColor(26, 31, 41)
LINE = QColor(38, 44, 56)
TEXT = QColor(233, 237, 243)
MUTED = QColor(139, 147, 163)
DIM = QColor(107, 116, 134)

STYLE = """
QWidget { font-family: "Segoe UI"; font-size: 10pt; color: #e9edf3; }
QMainWindow, QDialog, QStackedWidget, QScrollArea, #page { background: #0b0d11; }
QScrollArea { border: none; }
QLabel { background: transparent; }
#side { background: #0e1116; border-right: 1px solid #262c38; }
#brand { font-size: 13pt; font-weight: 700; }
#card { background: #141820; border: 1px solid #262c38; border-radius: 12px; }
#hero { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #35251a, stop:0.5 #171a21, stop:1 #141820);
        border: 1px solid #3a2a1a; border-radius: 12px; }
#inner { background: #1a1f29; border: 1px solid #262c38; border-radius: 10px; }
#inner:hover { border-color: #3a4252; }
#advice { background: #2a2119; border: 1px solid #4a321b; border-radius: 10px; }
#h1 { font-size: 17pt; font-weight: 700; }
#h2 { font-size: 12pt; font-weight: 650; }
#big { font-size: 22pt; font-weight: 700; }
#mid { font-size: 15pt; font-weight: 650; }
#kicker { color: #6b7486; font-size: 8pt; font-weight: 600; }
#muted { color: #8b93a3; }
#gain { color: #2fd47b; }
#loss { color: #ff4d5e; }
#accent { color: #ffb35c; }
#warn { color: #ffc94a; }
#midgain { font-size: 15pt; font-weight: 650; color: #2fd47b; }
#midloss { font-size: 15pt; font-weight: 650; color: #ff4d5e; }
QPushButton { background: #1a1f29; border: 1px solid #303747; border-radius: 9px; padding: 8px 15px; }
QPushButton:hover { background: #232a37; }
QPushButton:focus { border-color: #ff8a1f; }
QPushButton:disabled { color: #5d6575; background: #141820; }
QPushButton#primary { background: #ff8a1f; color: #1a0d00; border: none; font-size: 11pt; font-weight: 700;
                      padding: 12px 24px; }
QPushButton#primary:hover { background: #ffa04a; }
QPushButton#primary:disabled { background: #5a3a1c; color: #1a0d00; }
QPushButton#update { background: #2a1c0d; border: 1px solid #ff8a1f; color: #ffb35c; font-weight: 700;
                     padding: 9px 10px; }
QPushButton#update:hover { background: #3a2610; }
QPushButton#update:disabled { color: #7a5a35; border-color: #5a3a1c; }
QPushButton#small { color: #8b93a3; padding: 3px 10px; font-size: 8pt; }
QPushButton#nav { background: transparent; border: none; border-left: 3px solid transparent; border-radius: 8px;
                  color: #8b93a3; text-align: left; padding: 10px 12px; }
QPushButton#nav:hover { background: #141820; }
QPushButton#nav:checked { background: #1a1f29; color: #e9edf3; border-left: 3px solid #ff8a1f; }
QPushButton#chip { background: transparent; border: 1px solid #303747; border-radius: 15px; color: #8b93a3;
                   padding: 6px 13px; }
QPushButton#chip:hover { color: #e9edf3; }
QPushButton#chip:checked { background: #2d2118; border-color: #ff8a1f; color: #e9edf3; }
QPushButton#corner { background: transparent; border: none; border-left: 3px solid transparent; border-radius: 8px; }
QPushButton#corner:hover { background: #1a1f29; }
QPushButton#corner:checked { background: #1a1f29; border-left: 3px solid #ff8a1f; }
QComboBox { background: #1a1f29; border: 1px solid #303747; border-radius: 9px; padding: 7px 12px; }
QDoubleSpinBox, QLineEdit { background: #1a1f29; border: 1px solid #303747; border-radius: 9px; padding: 6px 10px; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: #1a1f29; border: 1px solid #303747; selection-background-color: #4a321b; }
QTableWidget { background: transparent; border: none; gridline-color: transparent; outline: none; }
QTableWidget::item { border-bottom: 1px solid #1d222c; padding: 7px 8px; }
QTableWidget::item:selected { background: #2d2118; color: #ffffff; }
QHeaderView { background: transparent; }
QHeaderView::section { background: transparent; color: #6b7486; border: none; border-bottom: 1px solid #262c38;
                       padding: 7px 8px; }
QSlider { min-height: 22px; }
QSlider::groove:horizontal { height: 6px; border-radius: 3px; background: #262c38; }
QSlider::sub-page:horizontal { height: 6px; border-radius: 3px; background: #ff8a1f; }
QSlider::handle:horizontal { width: 16px; height: 16px; margin: -5px 0; border-radius: 8px; background: #ffffff; }
QPlainTextEdit { background: #0e1116; border: 1px solid #262c38; border-radius: 8px; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: #303747; border-radius: 5px; min-width: 30px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: #303747; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page { background: none; height: 0; width: 0; }
"""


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
    app.setStyle("Fusion")
    pal = QPalette()
    for role, color in ((QPalette.ColorRole.Window, BG), (QPalette.ColorRole.Base, PANEL2),
                        (QPalette.ColorRole.AlternateBase, PANEL), (QPalette.ColorRole.Button, PANEL),
                        (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.WindowText, TEXT),
                        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, ACCENT),
                        (QPalette.ColorRole.HighlightedText, QColor(17, 17, 17)),
                        (QPalette.ColorRole.ToolTipBase, PANEL), (QPalette.ColorRole.ToolTipText, TEXT),
                        (QPalette.ColorRole.PlaceholderText, MUTED)):
        pal.setColor(role, color)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, MUTED)
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, MUTED)
    app.setPalette(pal)
    app.setStyleSheet(STYLE)
    app.setWindowIcon(app_icon())
