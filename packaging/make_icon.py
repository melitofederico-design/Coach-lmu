"""Writes packaging/coach_lmu.ico from the icon drawn in coach_lmu/ui/theme.py (run before PyInstaller)."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from coach_lmu.ui.theme import ico_bytes  # noqa: E402

app = QGuiApplication([])
out = Path(__file__).with_name("coach_lmu.ico")
out.write_bytes(ico_bytes())
print(f"{out} ({out.stat().st_size} bytes)")
