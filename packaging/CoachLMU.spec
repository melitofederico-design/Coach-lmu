# PyInstaller spec (build: python packaging/make_icon.py && pyinstaller packaging/CoachLMU.spec).
# One folder with two programs sharing the same files:
#   CoachLMU.exe      windowed: the main window (Start menu / desktop shortcut)
#   CoachLMU-cli.exe  console: the command line (record, analyze, report, diagnose, live, ...)
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, copy_metadata

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
ICON = os.path.join(SPECPATH, "coach_lmu.ico")
ICON = ICON if sys.platform == "win32" and os.path.exists(ICON) else None
DATAS = [(os.path.join(ROOT, "coach_lmu", "default_config.toml"), "coach_lmu")]
VOICES = os.path.join(ROOT, "coach_lmu", "voices")          # python packaging/fetch_voice.py
if not os.path.exists(os.path.join(VOICES, "it_IT-paola-medium.onnx")):
    raise SystemExit("Voice missing: run python packaging/fetch_voice.py")
DATAS += [(VOICES, "coach_lmu/voices")]
DATAS += collect_data_files("piper_tts", includes=["espeak-ng-data/**"])
DATAS += copy_metadata("piper-tts")                        # with the licence texts
DATAS += [(os.path.join(ROOT, "docs", "THIRD_PARTY.md"), ".")]
BINARIES = collect_dynamic_libs("onnxruntime")
HIDDEN = ["PySide6.QtMultimedia", "PySide6.QtTextToSpeech", "piper_tts.voice", "piper_tts.espeakbridge"]
EXCLUDES = ["tkinter", "pytest", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
            "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtPdf"]


def analysis(script):
    return Analysis([script], pathex=[ROOT], binaries=BINARIES, datas=DATAS, hiddenimports=HIDDEN, excludes=EXCLUDES)


gui = analysis("coach_lmu_gui.py")
cli = analysis("coach_lmu_main.py")
MERGE((gui, "coach_lmu_gui", "CoachLMU"), (cli, "coach_lmu_main", "CoachLMU-cli"))

gui_exe = EXE(PYZ(gui.pure), gui.scripts, [], exclude_binaries=True, name="CoachLMU", console=False,
              icon=ICON, upx=False)
cli_exe = EXE(PYZ(cli.pure), cli.scripts, [], exclude_binaries=True, name="CoachLMU-cli", console=True,
              icon=ICON, upx=False)
coll = COLLECT(gui_exe, gui.binaries, gui.datas, cli_exe, cli.binaries, cli.datas, name="CoachLMU", upx=False)
