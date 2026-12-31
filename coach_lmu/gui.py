"""Desktop app entry point: the main window (double-click on CoachLMU.exe)."""

from __future__ import annotations

import argparse
import sys
import traceback


def _install_crash_handler() -> None:
    """A windowed exe has no console: unhandled errors go to crash.log and a message box."""
    from coach_lmu.ui.main_window import _log_error

    def hook(exc_type, exc, tb) -> None:
        path = _log_error("".join(traceback.format_exception(exc_type, exc, tb)))
        try:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.critical(None, "Coach LMU — errore",
                                 f"Si è verificato un errore: {exc}\n\nDettagli salvati in {path}.")
        except Exception:
            pass

    sys.excepthook = hook


def source_factory(kind: str, speed: float, config_loader):
    from coach_lmu.cli import _make_source

    def make():
        config = config_loader()
        ns = argparse.Namespace(source=kind, laps=4, seed=None, realtime=False)
        source = _make_source(ns, config)
        if source is not None and kind == "synthetic":
            source.speed = speed
        return source

    return make


def only_one(folder):
    """The lock that this copy of the app holds until it closes; None when another copy has it."""
    from PySide6.QtCore import QLockFile
    lock = QLockFile(str(folder / "app.lock"))
    lock.setStaleLockTime(0)                             # an app that is open for days is not a dead one
    if not lock.tryLock(0) and lock.error() == QLockFile.LockError.LockFailedError:
        return None
    return lock                                          # any other problem with the file must not stop the app


def run_gui(source: str = "lmu", selftest: bool = False, speed: float = 1.0) -> int:
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication

    from coach_lmu.cli import load_overlay_settings
    from coach_lmu.config import config_problem, safe_config
    from coach_lmu.storage import paths
    from coach_lmu.ui.main_window import MainWindow
    from coach_lmu.ui.theme import apply_theme

    paths.ensure_dirs()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName("Coach LMU")
    app.setQuitOnLastWindowClosed(False)            # closing the window ends and saves a running session first
    apply_theme(app)
    lock = None
    if not selftest:
        _install_crash_handler()
        lock = only_one(paths.data_dir())
        if lock is None:                                 # two copies would record and beep twice
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(None, "Coach LMU", "Coach LMU è già aperto: cerca la sua finestra nella barra delle applicazioni.")
            return 0
    config_loader = lambda: safe_config(paths.user_config_path())
    problem = config_problem(paths.user_config_path())
    if problem and not selftest:
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.warning(None, "Coach LMU", "Il file config.toml contiene un errore: uso i valori normali finché non lo correggi.\n\n"
                                               f"{problem}\n\n{paths.user_config_path()}")
    settings_path = paths.data_dir() / "overlay.json"
    settings = load_overlay_settings(config_loader(), settings_path)
    win = MainWindow(config_loader, settings, settings_path, source_factory(source, speed, config_loader))
    win.show()
    if selftest:
        win.load_latest()
    else:
        win.refresh_archive()                        # then the latest session
        win.find_lost()
        if source == "lmu" and sys.platform == "win32":
            from coach_lmu.sources.lmu_watch import LmuWatch
            from coach_lmu.sources.team_watch import TeamWatch
            win.watch(LmuWatch(), TeamWatch())
    if settings.check_updates and not selftest and sys.platform == "win32" and getattr(sys, "frozen", False):
        win.check_updates()
    if selftest:
        # checks that a packaged build has everything: config, database, Qt multimedia and speech
        from coach_lmu.ui.audio import QtAudio
        audio = QtAudio(config_loader()["hud"], paths.data_dir(), voice=True)
        report = paths.data_dir() / "selftest.txt"
        report.write_text(f"ok\nsessioni: {win.sessions.table.rowCount()}\nvoce: {audio.voice_status}\n", encoding="utf-8")
        from coach_lmu.ui import neural_voice
        if neural_voice.available():
            wav = neural_voice.shared().submit("Curva 1: prova.", 0.0, paths.data_dir() / "voice").result(60)
            with report.open("a", encoding="utf-8") as f:
                f.write(f"sintesi: ok, {wav.stat().st_size} byte\n")
        import ssl                                   # the update button needs HTTPS and the system certificates
        with report.open("a", encoding="utf-8") as f:
            f.write(f"https: {'ok' if ssl.create_default_context().cert_store_stats()['x509_ca'] else 'no'}\n")
        QTimer.singleShot(500, app.quit)
    rc = app.exec()
    win.hide()
    if lock is not None:
        lock.unlock()
    return rc


def main(argv: list[str] | None = None) -> int:
    from coach_lmu.cli import _utf8_streams
    _utf8_streams()
    p = argparse.ArgumentParser(prog="CoachLMU")
    p.add_argument("--source", choices=["synthetic", "lmu"], default="lmu" if sys.platform == "win32" else "synthetic")
    p.add_argument("--speed", type=float, default=1.0)
    p.add_argument("--selftest", action="store_true")
    args = p.parse_args(argv)
    return run_gui(args.source, args.selftest, args.speed)


if __name__ == "__main__":
    sys.exit(main())
