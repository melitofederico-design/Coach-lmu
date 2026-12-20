# PyInstaller spec for the Windows executable (build: pyinstaller packaging/CoachLMU.spec).
# One folder (fast start, no unpacking to %TEMP%), console kept for the CLI commands' output.
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    ["coach_lmu_main.py"],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "coach_lmu", "default_config.toml"), "coach_lmu")],
    hiddenimports=["PySide6.QtMultimedia", "PySide6.QtTextToSpeech"],
    excludes=["tkinter", "pytest", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
              "PySide6.Qt3DCore", "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtPdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="CoachLMU", console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="CoachLMU", upx=False)
