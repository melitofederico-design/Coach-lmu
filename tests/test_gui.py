"""Phase 6: main window, packaged-app self test, icon."""

from __future__ import annotations

import gc
import json
import sys
import os
import struct
import threading
import time
import weakref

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


def _record(*seeds, laps="1"):
    for s in seeds:
        assert main(["record", "--source", "synthetic", "--laps", laps, "--seed", str(s)]) == 0


def _settings_file():
    return json.loads((paths.data_dir() / "overlay.json").read_text())


def test_sessions_are_listed_newest_first_and_open_in_the_app(app, opened):
    _record(397, 5)
    w = _window()
    t = w.sessions.table
    assert t.rowCount() == 2
    assert t.item(0, 0).text() == "2" and t.item(0, 5).text().startswith("1:0")
    assert not w.sessions.open_btn.isEnabled()
    t.selectRow(1)
    assert w.sessions.open_btn.isEnabled() and w.sessions.laps.rowCount() > 0
    w.sessions.open_btn.click()
    assert _wait(app, lambda: not w.busy)
    assert w.pages.currentIndex() == 1 and w.result[0] == 1 and "Sessione #1" in w.analysis.subtitle.text()
    w.analysis.export_btn.click()                            # the HTML report is still there
    assert _wait(app, lambda: opened)
    assert opened[0].endswith("report-sessione-1.html")


def test_home_and_analysis_show_the_latest_session(app):
    _record(397, laps="5")
    w = _window()
    assert w.home.last.title.text() == "Benvenuto"
    w.load_latest()
    assert _wait(app, lambda: not w.busy)
    ka = w.result[1].keys[0]
    co = w.result[3][ka.key.as_id()]
    assert w.pages.currentIndex() == 0 and w.home.last.title.text() == ka.key.track
    assert w.home.last.plan_row.count() == len(co.plan) > 0
    assert len(w.analysis.rows) == len(ka.corners) == 6
    losses = [r.loss for r in w.analysis.rows.values()]
    assert losses == sorted(losses, reverse=True)
    number = co.plan[-1].corner
    w.home.corner_opened.emit(number)
    assert w.pages.currentIndex() == 1 and w.analysis.selected == number
    a = w.analysis
    texts = [a.cmp_box.itemText(i) for i in range(a.cmp_box.count())]
    assert any(t.startswith("Media") for t in texts) and any(t.startswith("Giro ideale") for t in texts)
    w.resize(1300, 860)
    for i in range(a.cmp_box.count()):                       # every comparison, corner and whole lap
        a.cmp_box.setCurrentIndex(i)
        for zoom in ("corner", "lap"):
            a.zoom.buttons[zoom].click()
            assert not a.map.grab().isNull() and not a.charts.grab().isNull()
    a._hover(500.0)
    assert a.map.cursor_d == 500.0


def test_mean_comparison_agrees_with_the_corner_losses(app):
    """The map of the mean lap and the corner list must tell the same story."""
    from coach_lmu.ui.charts import MEAN, Compared
    _record(397, laps="5")
    w = _window()
    w.load_latest()
    assert _wait(app, lambda: not w.busy)
    ka = w.result[1].keys[0]
    cmp = Compared.build(ka, MEAN)
    delta = cmp.t - ka.reference.t
    laps = [lap for lap in ka.valid_laps if not lap.is_reference]
    assert delta[-1] == pytest.approx(sum(lap.delta_ref for lap in laps) / len(laps), abs=0.02)


def test_a_corner_can_be_renamed_in_the_app(app, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    _record(397, laps="4")
    w = _window()
    w.load_latest()
    assert _wait(app, lambda: not w.busy)
    w.analysis.select_corner(3)
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: (" Tertre Rouge ", True)))
    w.analysis.rename_btn.click()
    assert _wait(app, lambda: not w.busy)
    assert w.analysis.rows[3].name == "Tertre Rouge"


def test_a_session_without_valid_laps_does_not_break_the_page(app):
    from coach_lmu.storage.recording import RecordingWriter
    events = SyntheticSource(SyntheticScenario(laps=("out", "in"))).events
    path = paths.recordings_dir() / "short.clmu"
    paths.ensure_dirs()
    w = RecordingWriter(path, {"source": "synthetic"}, 1.0)
    for e in events:
        w.write(e)
    w.close()
    win = _window()
    win._analyze(str(path), after_live=False, show=True)
    assert _wait(app, lambda: not win.busy)
    assert win.result is not None and not win.analysis.body.isVisibleTo(win.analysis)
    assert "nessun giro valido" in win.analysis.subtitle.text()


def test_settings_are_saved_and_shared_between_pages(app):
    w = _window()
    w.setup.reaction.setValue(30)
    w.home.hud.switches["map"].click()
    w.home.controls.audio_only.click()
    w.setup.opacity.setValue(50)
    w.home.controls.switches["voice_cues"].click()
    w.home.controls.focus.buttons["vmin"].click()
    data = _settings_file()
    assert data["reaction_time_s"] == 0.3 and data["audio_only"] is True and data["opacity"] == 0.5
    assert data["elements"] == ["delta", "next", "count", "map"]
    assert data["voice"] is True and data["voice_cues"] is False and data["focus"] == "vmin"
    assert not w.home.hud.switches["map"].isEnabled() and w.setup.element_opacity["map"][0].isVisibleTo(w.setup)
    w.home.controls.audio_only.click()
    assert w.home.hud.switches["map"].isEnabled() and _settings_file()["audio_only"] is False
    w.home.hud.look_requested.emit()
    assert w.pages.currentIndex() == 5


def test_beep_and_voice_volumes_are_separate_saved_and_audible_at_once(app):
    w = _window()
    c = w.home.controls
    assert (c.beep_volume.value(), c.voice_volume.value()) == (80, 100)
    w.setup.beep_test.click()
    w.setup.voice_test.click()
    c.beep_volume.setValue(30)
    c.voice_volume.setValue(0)
    data = _settings_file()
    assert (data["beep_volume"], data["voice_volume"]) == (0.3, 0.0)
    assert c.voice_text.text() == "muto"
    assert w._test_beep._beep.volume() == pytest.approx(0.3, abs=0.01)
    if w._test_audio.neural is not None:
        assert w._test_audio.neural.volume == 0.0
    c.beep_volume.sliderReleased.emit()                      # the new volume is heard
    assert w._test_beep._beep.volume() == pytest.approx(0.3, abs=0.01)
    assert _window().home.controls.beep_volume.value() == 30         # still there at the next start


def test_hud_can_be_arranged_without_the_game(app):
    w = _window()
    w.home.hud.arrange.setChecked(True)
    hud = w._preview
    assert hud is not None and hud.elements["delta"].isVisible() and not hud.elements["delta"].locked
    hud.elements["delta"].moved.emit("delta", 70, 80)
    assert _settings_file()["positions"] == {"delta": [70, 80]}
    assert w.home.hud.preview.boxes()["delta"].x() == pytest.approx(70 / w.screen().geometry().width())
    w.home.hud.switches["map"].click()                       # changes show up at once
    assert hud.elements["map"].isVisible()
    w.setup.reset_requested.emit()
    assert _settings_file()["positions"] == {}
    w.home.hud.arrange.setChecked(False)
    assert w._preview is None


def test_voice_choice_is_saved_and_can_be_tried(app, monkeypatch):
    import coach_lmu.ui.audio as A
    from coach_lmu.ui.audio import VoiceOption
    fake = [VoiceOption("sapi", "Microsoft Diego (Natural) - Italian (Italy)"), VoiceOption("winrt", "Microsoft Elsa")]
    monkeypatch.setattr(A, "italian_voices", lambda: A.rank_voices(fake))
    w = _window()
    box = w.setup.voice_combo
    labels = [box.itemText(i) for i in range(box.count())]
    assert labels[0].startswith("Automatica") and "naturale" in labels[1] and "Elsa" in labels[2]
    box.setCurrentIndex(2)
    assert _settings_file()["voice_name"] == "winrt/Microsoft Elsa"
    w.setup.voice_test.click()                               # offscreen: no real engine, must not raise
    assert w.setup.voice_note.text().startswith("Voce:")


def test_live_from_the_main_window_then_analysis(app, monkeypatch):
    errors = []                                              # Qt prints what fails in a slot and goes on
    monkeypatch.setattr(sys, "excepthook", lambda *e: errors.append(e[1]))
    factory = lambda: SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying", "in")), speed=60.0)
    w = _window(factory)
    w.settings.voice = False
    w.show()
    ended_on = []
    for _ in range(2):                                       # the panel is reused by the second run
        w.home.start_btn.click()
        run = w.run
        for part in (run, run.overlay, run.controller, run.audio):
            weakref.finalize(part, lambda: ended_on.append(threading.current_thread()))
        del part
        assert run is not None and w.isVisible() and not w.home.start_btn.isEnabled()
        assert w.home.live.isVisible() and run.overlay.isVisible() and not w.home.last.isVisible()
        w.setup.opacity.setValue(w.setup.opacity.value() - 5)     # applied while driving
        w.home.controls.beep_volume.setValue(w.home.controls.beep_volume.value() - 5)
        assert w.home.controls.stop_btn.isVisible() and not w.home.start_btn.isVisible()
        w.home.hud.arrange.click()                                # drag the boxes with the game on
        assert not run.overlay.locked
        w.home.hud.arrange.click()
        assert run.overlay.locked
        assert _wait(app, lambda: w.home.live.title.text().startswith("Giro"), timeout=20)
        assert run.audio._beep.volume() == pytest.approx(w.settings.beep_volume, abs=0.01)
        assert run.overlay.elements["delta"].windowOpacity() == pytest.approx(w.settings.opacity, abs=0.01)
        assert _wait(app, lambda: w.run is None and not w.busy, timeout=120)
        assert not run.overlay.isVisible() and w.home.start_btn.isEnabled()
        assert w.pages.currentIndex() == 1
        w.go(0)
    assert errors == []
    assert w.sessions.table.rowCount() == 2 and w.result[0] == 2
    del run
    gc.collect()
    # Qt objects destroyed by a worker thread crash the app
    assert len(ended_on) == 8 and set(ended_on) == {threading.main_thread()}


def test_live_stopped_before_any_lap_records_nothing_useful(app, opened):
    factory = lambda: SyntheticSource(SyntheticScenario(laps=("out",)), speed=1.0)
    w = _window(factory)
    w.start_live()
    _wait(app, lambda: w.run is not None and w.run.session.worker.samples > 50, timeout=10)
    w.home.live.stop_requested.emit()
    assert _wait(app, lambda: w.run is None and "niente da analizzare" in w.status.text(), timeout=30)
    assert not opened and w.sessions.table.rowCount() == 0


def test_closing_the_window_while_driving_saves_the_session_before_quitting(app, monkeypatch):
    quits = []
    monkeypatch.setattr(QtWidgets.QApplication, "quit", staticmethod(lambda: quits.append(1)))
    factory = lambda: SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying")), speed=60.0)
    w = _window(factory)
    w.settings.voice = False
    w.show()
    w.start_live()
    assert _wait(app, lambda: w.run.session.worker.tracker.lap >= 2, timeout=60)
    w.close()
    assert not quits
    assert _wait(app, lambda: quits, timeout=60)
    w.sessions.refresh()
    assert w.sessions.table.rowCount() == 1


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


def test_update_button(app, monkeypatch, tmp_path):
    from coach_lmu import updater
    up = updater.Update("9.1.0", "CoachLMU-Setup-9.1.0.exe", "u", 128_000_000, "0" * 64, "- Una novità")
    answers = [updater.UpdateError("GitHub non risponde"), None, up]

    def check():
        res = answers.pop(0)
        if isinstance(res, Exception):
            raise res
        return res
    monkeypatch.setattr(updater, "check", check)
    win = _window()
    win.show()
    note = win.setup.update_note
    for expected in ("GitHub non risponde", "Hai già l'ultima versione"):
        win.setup.update_btn.click()
        assert _wait(app, lambda: expected in note.text(), 10) and not win.update_btn.isVisible()
    win.setup.update_btn.click()
    assert _wait(app, win.update_btn.isVisible, 10)
    assert "9.1.0" in win.update_btn.text() and "Una novità" in note.text()

    win.run = object()                                          # driving: never update
    win._buttons()
    assert not win.update_btn.isEnabled() and not win.setup.update_btn.isEnabled()
    win.install_update()
    assert not win._updating
    win.run = None
    win._buttons()

    started, quits = [], []
    monkeypatch.setattr(updater, "can_install", lambda: True)
    monkeypatch.setattr(updater, "launch_installer", started.append)
    monkeypatch.setattr(QtWidgets.QApplication, "quit", staticmethod(lambda: quits.append(1)))

    def broken(*_a):
        raise updater.UpdateError("il file scaricato non corrisponde")
    monkeypatch.setattr(updater, "download", broken)
    win.update_btn.click()
    assert _wait(app, lambda: "Aggiornamento non riuscito" in win.status.text(), 10)
    assert not started and win.update_btn.isEnabled() and win.home.start_btn.isEnabled()
    monkeypatch.setattr(updater, "download", lambda *_a: tmp_path / "setup.exe")
    win.update_btn.click()
    assert not win.home.start_btn.isEnabled()                   # no session can start meanwhile
    assert _wait(app, lambda: quits, 10) and started == [tmp_path / "setup.exe"]
    win.hide()


def test_choice_of_whom_to_follow_is_saved(app):
    win = _window()
    win.home.controls.reference.buttons["self"].click()
    assert json.loads((paths.data_dir() / "overlay.json").read_text(encoding="utf-8"))["reference"] == "self"
    win.hide()


def test_line_view_and_progress_pages(app):
    from coach_lmu.ui.main_window import PROGRESS
    _record(1, 2, laps="3")
    win = _window()
    win.show()
    win.load_latest()
    assert _wait(app, lambda: not win.busy and win.result is not None)
    win.go(1)
    win.analysis.zoom.buttons["line"].click()
    assert win.analysis.lines.isVisible() and not win.analysis.charts.isVisible()
    assert "In staccata" in win.analysis.line_note.text()
    for i in range(win.analysis.cmp_box.count()):                # one lap, the mean, the ideal lap (no line)
        win.analysis.cmp_box.setCurrentIndex(i)
        assert not win.analysis.lines.grab().isNull()
    assert "non ha una sola linea" in win.analysis.line_note.text()
    # both sessions must be analyzed before they can be compared
    win.open_session(1)
    assert _wait(app, lambda: not win.busy)
    win.go(PROGRESS)
    assert _wait(app, lambda: not win.busy and win.progress.chart_card.isVisible())
    assert len(win.progress.chart.points) == 2 and win.progress.table.rowCount() == 6
    assert "Dalla sessione #1" in win.progress.summary.text()
    win.hide()


def test_setup_page_reads_the_drivers_file(app, tmp_path, monkeypatch):
    from coach_lmu.ui.main_window import SETUP
    from test_setup import svm
    folder = tmp_path / "game" / "Synthetic Ring"
    folder.mkdir(parents=True)
    monkeypatch.setenv("COACH_LMU_SETUPS_DIR", str(tmp_path / "game"))
    mine = folder / "mine.svm"
    mine.write_bytes(svm(car="Synthetic_GT3 GT3").encode("cp1252"))
    _record(1, laps="4")
    win = _window()
    win.show()
    win.load_latest()
    assert _wait(app, lambda: not win.busy and win.result is not None)
    win.go(SETUP)
    page = win.trials
    assert _wait(app, lambda: not win.busy and page.view.used is not None)
    assert page.view.used_ref == "Synthetic Ring/mine" and not page.uneven.isHidden()
    assert "(ora b22)" in page.title.text()
    page.skip_btn.click()
    assert "b22" not in page.title.text()
    (folder / "zz.svm").write_bytes(svm(car="Synthetic_GT3 GT3", spring=5).encode("cp1252"))
    mine.write_bytes(svm(car="Synthetic_GT3 GT3", bias=23).encode("cp1252"))
    t = time.time() + 5
    os.utime(mine, (t, t))
    before = mine.read_bytes()
    _record(2, laps="4")
    win.load_latest()
    assert _wait(app, lambda: not win.busy and win.result[0] == 2)
    win.go(SETUP)
    assert _wait(app, lambda: not win.busy and len(page.view.trials) == 1)
    assert [d.as_text() for d in page.view.trials[0].changes] == ["Ripartizione di frenata: b22 → b23"]
    assert page.view.trials[0].verdict.laps == 4
    best = page.view.best                                        # kept from its session, whatever the file says now
    assert best.setup.values["CONTROLS.RearBrake"].label == ("b23" if best.is_last else "b22")
    assert page.best_table.rowCount() == (0 if best.is_last else 1)
    # the file of that lap comes back byte for byte, but never into the game's folder
    monkeypatch.setattr("coach_lmu.ui.main_window.QFileDialog.getSaveFileName", lambda *a: (str(target), ""))
    kept = svm(car="Synthetic_GT3 GT3", bias=23 if best.is_last else 22).encode("cp1252")
    target = tmp_path / "out.svm"
    page.save_btn.click()
    assert target.read_bytes() == kept and "Salvato in" in page.said.text()
    target = folder / "new.svm"
    page.save_btn.click()
    assert not target.exists() and "Non scrivo" in page.said.text()
    page.all_btn.click()
    assert page.best_table.rowCount() == len(best.setup.values)
    page._chosen(next(i for i, f in enumerate(page.view.files) if f.name == "zz"))
    assert _wait(app, lambda: not win.busy and page.view.used_ref == "Synthetic Ring/zz")
    assert mine.read_bytes() == before and len(list(folder.iterdir())) == 2              # the game folder is untouched
    win.hide()


def test_the_engineer_page_from_debrief_to_diary(app):
    _record(397, laps="8")
    w = _window()
    w.load_latest()
    assert _wait(app, lambda: not w.busy)
    w.nav.button(6).click()
    assert _wait(app, lambda: not w.busy)
    p = w.engineer
    assert w.pages.currentIndex() == 6 and p.view.report.enough and p.stack.isVisibleTo(p)
    from dataclasses import replace
    from coach_lmu.core.engineer import Topic
    topic = Topic("late_throttle", 2, "Curva 2", 0.12, 0.05, 0.07, "Curva 3", 4.0, 7, 7, 0, ((0.1, True), (0.2, True), (3.0, False)),
                  "throttle_on", -1, 4.0, 700.0, 696.0, 7.0, "medium", "few")
    view = replace(p.view, report=replace(p.view.report, topics=[topic, replace(topic, corner=5, name="Curva 5")]))
    p.show_view(view)
    for tab in ("plan", "diary", "debrief"):
        p.tabs.buttons[tab].click()
        assert not p.grab().isNull()
    p.start_btn.click()
    assert _wait(app, lambda: not w.busy)
    assert p.view.trial["corner"] == 2 and p.start_btn is None and p.diary.rowCount() == 1
    p.stop_btn.click()
    assert _wait(app, lambda: not w.busy)
    assert p.view.trial is None and p.view.diary[0]["status"] == "stopped"


def test_the_engineer_page_without_sessions(app):
    w = _window()
    w.go(6)
    assert _wait(app, lambda: not w.busy)
    assert w.engineer.view.report is None and not w.engineer.stack.isVisibleTo(w.engineer)
