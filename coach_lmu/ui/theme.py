"""Look of the desktop app: dark theme shared with the HUD, and the app icon (drawn, no image files)."""

from __future__ import annotations

import struct

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPalette, QPen, QPixmap

ACCENT = QColor(255, 140, 0)
BG = QColor(20, 23, 30)
PANEL = QColor(30, 34, 43)
TEXT = QColor(235, 237, 240)
MUTED = QColor(160, 165, 175)

STYLE = """
QWidget { font-size: 10pt; }
QGroupBox { border: 1px solid #2c313c; border-radius: 8px; margin-top: 14px; padding: 10px 8px 8px 8px; }
QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; color: #a0a5af; }
QPushButton { background: #2c313c; border: 1px solid #3a404d; border-radius: 6px; padding: 7px 14px; }
QPushButton:hover { background: #363c49; }
QPushButton:disabled { color: #6b707a; }
QPushButton#primary { background: #ff8c00; color: #111; border: none; font-weight: bold; padding: 10px 18px; }
QPushButton#primary:hover { background: #ffa033; }
QPushButton#primary:disabled { background: #6b4a20; color: #333; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #5a6170; border-radius: 3px; background: #1b1e26; }
QCheckBox::indicator:checked { background: #ff8c00; border-color: #ff8c00; }
QTableWidget { background: #1b1e26; gridline-color: #2c313c; border: 1px solid #2c313c; border-radius: 6px; }
QHeaderView::section { background: #252a34; color: #a0a5af; border: none; padding: 5px; }
QTableWidget::item:selected { background: #4a3410; color: #fff; }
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
    for role, color in ((QPalette.ColorRole.Window, BG), (QPalette.ColorRole.Base, QColor(27, 30, 38)),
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
