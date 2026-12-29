"""Phase 6: main window, packaged-app self test, icon."""

from __future__ import annotations

import json
import struct
import time

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from coach_lmu.cli import load_overlay_settings, main  # noqa: E402
from coach_lmu.config import load_config  # noqa: E402
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource  # noqa: E402
from coach_lmu.storage import paths  # noqa: E402


@pytest.fixture
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _window(source_factory=lambda: None):
    from coach_lmu.ui.main_window import MainWindow
    loader = lambda: load_config(paths.user_config_path())
    sp = paths.data_dir() / "overlay.json"
    return MainWindow(loader, load_overlay_settings(loader(), sp), sp, source_factory)


def _wait(app, cond, timeout=60.0):
    end = time.time() + timeout
    while not cond() and time.time() < end:
        app.processEvents()
        time.sleep(0.005)
    return cond()


@pytest.fixture
def opened(monkeypatch):
    from PySide6.QtGui import QDesktopServices
    urls = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: urls.append(url.toLocalFile())))
    return urls


def test_selftest_of_the_packaged_app(app):
    from coach_lmu.gui import run_gui
    assert run_gui(source="synthetic", selftest=True) == 0
    text = (paths.data_dir() / "selftest.txt").read_text(encoding="utf-8")
    assert text.startswith("ok") and "voce:" in text


def test_sessions_are_listed_newest_first_and_report_opens(app, opened):
    assert main(["record", "--source", "synthetic", "--laps", "1"]) == 0
    assert main(["record", "--source", "synthetic", "--laps", "1", "--seed", "5"]) == 0
    w = _window()
    assert w.table.rowCount() == 2
    assert w.table.item(0, 0).text() == "2" and w.table.item(0, 5).text().startswith("1:0")
    assert not w.report_btn.isEnabled()
    w.table.selectRow(1)
    assert w.report_btn.isEnabled()
    w.open_report()
    assert _wait(app, lambda: opened)
    assert opened[0].endswith("report-sessione-1.html")
    assert "Sessione #1 analizzata" in w.status.text()


def test_settings_are_saved(app):
    w = _window()
    w.reaction.setValue(0.3)
    w.audio_only.setChecked(True)
    w.opacity.setValue(50)
    data = json.loads((paths.data_dir() / "overlay.json").read_text())
    assert data["reaction_time_s"] == 0.3 and data["audio_only"] is True and data["opacity"] == 0.5



def test_voice_choice_is_saved_and_can_be_tried(app, monkeypatch):
    import coach_lmu.ui.audio as A
    from coach_lmu.ui.audio import VoiceOption
    fake = [VoiceOption("sapi", "Microsoft Diego (Natural) - Italian (Italy)"), VoiceOption("winrt", "Microsoft Elsa")]
    monkeypatch.setattr(A, "italian_voices", lambda: A.rank_voices(fake))
    w = _window()
    labels = [w.voice_combo.itemText(i) for i in range(w.voice_combo.count())]
    assert labels[0].startswith("Automatica") and "naturale" in labels[1] and "Elsa" in labels[2]
    w.voice_combo.setCurrentIndex(2)
    data = json.loads((paths.data_dir() / "overlay.json").read_text())
    assert data["voice_name"] == "winrt/Microsoft Elsa"
    w.test_voice()                                   # offscreen: no real engine, must not raise
    assert w.status.text().startswith("Voce:")

def test_live_from_the_main_window_then_report(app, opened, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        staticmethod(lambda *a, **k: asked.append(a) or QMessageBox.StandardButton.Yes))
    factory = lambda: SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying", "in")), speed=60.0)
    w = _window(factory)
    w.settings.voice = False
    w.show()
    w.start_live()
    assert w.run is not None and not w.isVisible() and not w.start_btn.isEnabled()
    assert w.run.panel.isVisible() and w.run.overlay.isVisible()
    assert _wait(app, lambda: opened, timeout=120)
    assert asked and w.isVisible() and w.run is None
    assert opened[0].endswith("report-sessione-1.html")
    assert w.table.rowCount() == 1 and w.start_btn.isEnabled()


def test_live_stopped_before_any_lap_records_nothing_useful(app, opened, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    asked = []
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: asked.append(a)))
    factory = lambda: SyntheticSource(SyntheticScenario(laps=("out",)), speed=1.0)
    w = _window(factory)
    w.start_live()
    _wait(app, lambda: w.run is not None and w.run.session.worker.samples > 50, timeout=10)
    w.run.stop()
    assert _wait(app, lambda: w.run is None and "niente da analizzare" in w.status.text(), timeout=30)
    assert not opened and not asked
    assert w.table.rowCount() == 0


def test_diagnose_button_outside_windows_explains(app, monkeypatch):
    import sys
    from PySide6.QtWidgets import QMessageBox
    if sys.platform == "win32":
        pytest.skip("non-Windows behaviour")
    shown = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: shown.append(a[2])))
    _window().run_diagnose()
    assert shown and "Windows" in shown[0]


def test_icon_is_a_valid_ico_with_all_sizes(app):
    from coach_lmu.ui.theme import ico_bytes
    data = ico_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind, count) == (0, 1, 7)
    sides = [data[6 + 16 * i] or 256 for i in range(count)]
    assert sides == [16, 24, 32, 48, 64, 128, 256]
    size, offset = struct.unpack_from("<II", data, 6 + 8)
    assert data[offset:offset + 8] == b"\x89PNG\r\n\x1a\n"


def test_cli_exe_without_arguments_prints_help():
    import subprocess
    import sys
    from pathlib import Path
    script = Path(__file__).resolve().parents[1] / "packaging" / "coach_lmu_main.py"
    r = subprocess.run([sys.executable, str(script)], capture_output=True, timeout=60,
                       cwd=Path(__file__).resolve().parents[1],
                       env={**__import__("os").environ, "PYTHONPATH": str(script.parents[1])})
    assert r.returncode == 0 and b"usage" in r.stdout
