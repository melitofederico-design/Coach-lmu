"""Main window of the desktop app: sidebar plus the pages home, analysis, sessions and settings.

The window stays open while the coach runs (the home page shows the live
state). Analyses run on a worker thread, one at a time.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QStandardPaths, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QFont, QPixmap
from PySide6.QtWidgets import (QFileDialog, QApplication, QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPlainTextEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from coach_lmu import __version__
from coach_lmu.core.autopilot import START, STOP, AutoRule
from coach_lmu.sources.base import TelemetrySource
from coach_lmu.storage import paths
from coach_lmu.ui.engineer_page import EngineerPage
from coach_lmu.ui.gui_gc import ensure_gui_gc
from coach_lmu.ui.overlay import Overlay, OverlaySettings
from coach_lmu.ui.pages import AnalysisPage, ProgressPage, SessionsPage, SettingsPage, scrolled
from coach_lmu.ui.setup_page import SetupPage
from coach_lmu.ui.strategy_page import StrategyPage
from coach_lmu.ui.theme import draw_icon
from coach_lmu.ui.track_page import HomePage
from coach_lmu.ui.widgets import NavButton, label

SourceFactory = Callable[[], TelemetrySource | None]
HOME, ANALYSIS, PROGRESS, SETUP, SESSIONS, SETTINGS, ENGINEER, STRATEGY = range(8)
NAV = ((HOME, "track", "In pista"), (ENGINEER, "engineer", "Ingegnere"), (STRATEGY, "strategy", "Strategia"), (ANALYSIS, "analysis", "Analisi"),
       (PROGRESS, "progress", "Progressi"), (SETUP, "setup", "Assetto"), (SESSIONS, "sessions", "Sessioni"),
       (SETTINGS, "settings", "Impostazioni"))


class MainWindow(QMainWindow):
    analysis_ready = Signal(object, bool, bool)     # result | None | "empty", after_live, open it
    setup_ready = Signal(object)                    # SetupView | None
    team_seen = Signal(object)                      # TeamView, once a second
    strategy_ready = Signal(object)                 # StrategyView | None
    engineer_ready = Signal(object)                 # EngineerView | None
    progress_ready = Signal(object, object)         # keys | None, Progress | None
    presence = Signal(object)                       # autopilot.Presence, once a second
    watch_failing = Signal(bool)                    # the game cannot be looked at: the coach cannot start by itself
    archive_step = Signal(int, int)                 # session being analysed again, how many
    archive_ready = Signal(object)                  # refresh.Refreshed | None
    lost_found = Signal(object)                     # list[recovery.Lost] | None
    lost_added = Signal(object)                     # how many | None
    report_ready = Signal(object)                   # Path | None
    update_checked = Signal(object, bool)           # Update | None | str error, asked by the user
    update_progress = Signal(int)
    update_downloaded = Signal(object)              # Path | str error
    diagnose_done = Signal(object)                  # (ok, text, report path) | str error

    def __init__(self, load_config: Callable[[], dict], settings: OverlaySettings, settings_path: Path | None,
                 source_factory: SourceFactory) -> None:
        super().__init__()
        ensure_gui_gc()
        self.load_config, self.settings, self.settings_path = load_config, settings, settings_path
        self.source_factory = source_factory
        self.rule = AutoRule(load_config()["auto"])
        self._watching = False
        self._watch_failing, self.watch_every_s = False, 1.0
        self._stopped_alone = False                 # the last run ended because the driver came back
        self._lost: list = []
        self.run = None
        self.result = None                          # what the analysis page shows
        self._notice = ""                           # what the refresh of the archive did, until the next session
        self._jobs = 0                              # analyses, exports and diagnosis still running
        self._job_lock = threading.Lock()
        self._quit_when_done = False
        self._preview: Overlay | None = None
        self._test_audio = None
        self._test_beep = None
        self.diagnose_lead_s = 10.0                 # time to switch back to the game before sampling
        self.setWindowTitle("Coach LMU")
        self.setMinimumSize(1250, 620)
        room = self.screen().availableGeometry()
        self.resize(min(1360, room.width()), min(900, room.height() - 40))
        queued = Qt.ConnectionType.QueuedConnection
        self.analysis_ready.connect(self._on_analysis, queued)
        self.report_ready.connect(self._on_report, queued)
        self.progress_ready.connect(self._on_progress, queued)
        self.setup_ready.connect(self._on_setup, queued)
        self.engineer_ready.connect(self._on_engineer, queued)
        self.strategy_ready.connect(self._on_strategy, queued)
        self.diagnose_done.connect(self._on_diagnose, queued)
        self.update_checked.connect(self._on_update_checked, queued)
        self.presence.connect(self._on_presence, queued)
        self.lost_found.connect(self._on_lost, queued)
        self.archive_step.connect(self._on_archive_step, queued)
        self.archive_ready.connect(self._on_archive, queued)
        self.lost_added.connect(self._on_lost_added, queued)
        self.update_progress.connect(self._on_update_progress, queued)
        self.update_downloaded.connect(self._on_update_downloaded, queued)
        self.new_version = None                          # the newer version found, if any
        self._updating = False

        root = QWidget()
        row = QHBoxLayout(root)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._sidebar())
        self.pages = QStackedWidget()
        self.home = HomePage(settings)
        self.analysis = AnalysisPage()
        self.progress = ProgressPage()
        self.trials = SetupPage()
        self.engineer = EngineerPage()
        self.strategy = StrategyPage(load_config())
        self.sessions = SessionsPage()
        self.setup = SettingsPage(settings)
        for page in (self.home, scrolled(self.analysis), scrolled(self.progress), scrolled(self.trials), self.sessions, scrolled(self.setup),
                     scrolled(self.engineer), scrolled(self.strategy)):
            self.pages.addWidget(page)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(self.pages, 1)
        self.status = label("Pronto.", "muted", wrap=True)
        self.status.setContentsMargins(32, 6, 32, 8)
        col.addWidget(self.status)
        row.addLayout(col, 1)
        self.setCentralWidget(root)

        self.home.start_requested.connect(self.start_live)
        self.home.diagnose_requested.connect(self.run_diagnose)
        self.home.corner_opened.connect(self._open_home_corner)
        self.home.settings_changed.connect(self._settings_changed)
        self.home.reference_changed.connect(self._reference_changed)
        self.home.lost_accepted.connect(self.add_lost)
        self.home.lost_ignored.connect(self.ignore_lost)
        self.home.arrange_toggled.connect(self._arrange)
        self.home.look_requested.connect(lambda: self.go(SETTINGS))
        self.home.sample_requested.connect(self._sample)
        self.analysis.export_requested.connect(self.export_report)
        self.analysis.corner_renamed.connect(self._rename_corner)
        self.progress.key_requested.connect(self.load_progress)
        self.engineer.key_requested.connect(self.load_engineer)
        self.strategy.key_requested.connect(self.load_strategy)
        self._team = self._team_coach = self._team_audio = self._team_watch = None
        self.strategy.team.driver_chosen.connect(lambda n: self._team is not None and self._team.set_driver(n or None))
        self.strategy.team.load_typed.connect(lambda x: self._team is not None and self._team.set_load(x))
        self.strategy.team.car_chosen.connect(self._team_car)
        self.team_seen.connect(self._on_team, queued)
        self.watch_failing.connect(self._on_watch_failing, queued)
        self.engineer.trial_requested.connect(self._start_trial)
        self.engineer.trial_stopped.connect(self._stop_trial)
        self.trials.key_requested.connect(self.load_setup)
        self.trials.setup_chosen.connect(self._setup_chosen)
        self.trials.download_requested.connect(self.download_setup)
        self.trials.folder_requested.connect(self._open)
        self.sessions.open_requested.connect(self.open_session)
        self.sessions.selection_changed.connect(self._buttons)
        self.setup.changed.connect(self._settings_changed)
        self.setup.voice_test_requested.connect(self.test_voice)
        self.setup.beep_test_requested.connect(self.test_beep)
        self.setup.update_check_requested.connect(lambda: self.check_updates(asked=True))
        self.setup.update_requested.connect(self.install_update)
        self.setup.reset_requested.connect(self._reset_hud)
        self.setup.folder_requested.connect(lambda: self._open(paths.data_dir()))
        self.home_result = None
        self.go(HOME)
        self.sessions.refresh()
        self._buttons()

    def _sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("side")
        side.setFixedWidth(116)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(0, 16, 0, 12)
        lay.setSpacing(0)
        brand = QHBoxLayout()
        icon = QLabel()
        pix = QPixmap.fromImage(draw_icon(72))
        pix.setDevicePixelRatio(2.0)
        icon.setPixmap(pix)
        icon.setAccessibleName("Coach LMU")
        brand.addWidget(icon, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addLayout(brand)
        lay.addSpacing(10)
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        for i, icon_name, text in NAV:
            b = NavButton(icon_name, text)
            self.nav.addButton(b, i)
            lay.addWidget(b, 6)
        self.nav.idClicked.connect(self.go)
        lay.addStretch(1)
        self.update_btn = QPushButton()
        self.update_btn.setObjectName("update")
        self.update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_btn.clicked.connect(self.install_update)
        self.update_btn.hide()
        lay.addWidget(self.update_btn)
        lay.addSpacing(8)
        self.live_state = label("○  Coach spento", "kicker", wrap=True)
        self.live_state.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.live_state.setContentsMargins(6, 0, 6, 0)
        lay.addWidget(self.live_state)
        return side

    def go(self, page: int) -> None:
        self.nav.button(page).setChecked(True)
        self.pages.setCurrentIndex(page)
        if page == PROGRESS:
            self.load_progress()
        elif page == SETUP:
            self.load_setup(self.trials.view.key_id)
        elif page == ENGINEER:
            self.load_engineer()
        elif page == STRATEGY:
            self.load_strategy(self.strategy.view.key_id)

    # -- state -----------------------------------------------------------------
    @property
    def busy(self) -> bool:
        return self._jobs > 0

    def _buttons(self) -> None:
        self.home.start_btn.setEnabled(self.run is None and not self._updating)
        free = self.run is None and not self.busy and not self._updating
        self.update_btn.setEnabled(free)                      # never while driving or saving
        self.setup.update_btn.setEnabled(free if self.setup.update_ready else not self._updating)
        self.home.diag_btn.setEnabled(self.run is None and not self.busy)
        self.sessions.open_btn.setEnabled(self.sessions.selected() is not None and not self.busy)
        self.analysis.export_btn.setEnabled(self.result is not None and not self.busy)

    def _job(self, work: Callable[[], object], done: Callable[[object], None], text: str, name: str) -> None:
        """Run ``work`` off the GUI thread, one job at a time; ``done`` emits a signal with its result."""
        self._jobs += 1
        self._buttons()
        self.status.setText(text)

        def body() -> None:
            with self._job_lock:
                try:
                    res = work()
                except Exception:                            # shown to the user, details in crash.log
                    import traceback
                    _log_error(traceback.format_exc())
                    res = None
            try:
                done(res)
            except RuntimeError:                             # the window is gone
                pass

        threading.Thread(target=body, name=name, daemon=True).start()

    def _job_done(self) -> None:
        self._jobs -= 1
        self._buttons()
        if self._quit_when_done and not self.busy and self.run is None:
            QApplication.instance().quit()

    # -- settings --------------------------------------------------------------
    def _settings_changed(self) -> None:
        self.setup.sync()
        self.home.sync()
        if self.run is not None:
            self.run.controller.on_settings()                # applied to the HUD while driving, and saved
        elif self.settings_path is not None:
            self.settings.save(self.settings_path)
        for audio in (self._test_audio, self._test_beep):    # a sample still playing follows the sliders
            if audio is not None:
                audio.set_volumes(self.settings.beep_volume, self.settings.voice_volume)
        if self._preview is not None:
            self._preview.apply_settings()

    def test_voice(self) -> None:
        """Speak a sample advice with the selected voice."""
        from coach_lmu.ui.audio import SAMPLE_TEXT, QtAudio
        self._test_audio = QtAudio(self.load_config()["hud"], paths.data_dir(), voice=True,
                                   voice_name=self.settings.voice_name, beep_volume=self.settings.beep_volume,
                                   voice_volume=self.settings.voice_volume)
        if self._test_audio.voice_available:
            self._test_audio.say(SAMPLE_TEXT)
        self.setup.show_voice(f"Voce: {self._test_audio.voice_status}")

    def test_beep(self, kind: str = "brake") -> None:
        from coach_lmu.ui.audio import QtAudio
        self._test_beep = QtAudio(self.load_config()["hud"], paths.data_dir(), voice=False,
                                  beep_volume=self.settings.beep_volume)
        self._test_beep.beep(kind)

    def arrange_hud(self, on: bool) -> None:
        """Show the HUD unlocked, without the game, to drag its elements where they are wanted."""
        if self._preview is not None:
            self._preview.close()
            self._preview = None
        if on:
            self._preview = Overlay(self.settings)
            self._preview.moved.connect(self._settings_changed_quiet)
            self._preview.set_locked(False)
            self._preview.set_status("Trascinami dove vuoi")
            self._preview.show()

    def _hud_moved(self) -> None:
        self.home.hud.preview.update()

    def _arrange(self, on: bool) -> None:
        if self.run is not None:
            self.home.live.lock_changed.emit(not on)
        else:
            self.arrange_hud(on)

    def _sample(self, what: str) -> None:
        """The volume just chosen; while driving the coach itself is heard."""
        if self.run is None:
            self.test_voice() if what == "voice" else self.test_beep(what)

    def _settings_changed_quiet(self) -> None:
        self.home.hud.preview.update()
        if self.settings_path is not None:
            self.settings.save(self.settings_path)

    def _reset_hud(self) -> None:
        self.settings.positions.clear()
        self._settings_changed()

    def _reference_changed(self) -> None:
        if self.home_result is not None and self.run is None and not self.busy:
            self._analyze(str(self.home_result[0]), after_live=False, show=False)

    # -- sessions and analysis ---------------------------------------------------
    def refresh_archive(self) -> None:
        """After an update that changed which laps count: analyse the saved sessions again, once, then show the latest."""
        from coach_lmu.refresh import refresh
        self._job(lambda: refresh(lambda: self.run is not None or self._quit_when_done, self.archive_step.emit),
                  self.archive_ready.emit, "Controllo l'archivio…", "archive")

    def _on_archive_step(self, i: int, n: int) -> None:
        self.status.setText(f"Ricalcolo le uscite salvate con le regole nuove: {i} di {n}. Puoi già guidare.")

    def _on_archive(self, res) -> None:
        self._job_done()
        if res is None:
            self._notice = "Non sono riuscito a ricalcolare le uscite salvate: i dettagli sono in crash.log."
        elif res.sessions or res.failed:
            laps = ("nessun giro tolto" if not res.removed else "tolto 1 giro che non conta più" if res.removed == 1
                    else f"tolti {res.removed} giri che non contano più")
            self._notice = (f"Uscite ricalcolate: {res.sessions}, {laps}."
                            + (f" Non riuscite: {len(res.failed)}, dettagli in crash.log." if res.failed else "")
                            + ("" if res.finished else " Continuo al prossimo avvio.")
                            + f" L'archivio di prima è in {res.backup.name}.")
        if self.run is None and not self._quit_when_done:
            self.load_latest()
            self._refresh_page()
        if self._notice and not self.busy:
            self.status.setText(self._notice)

    def load_latest(self) -> None:
        ids = self.sessions.refresh()
        if ids:
            self._analyze(str(ids[0]), after_live=False, show=False)

    def open_session(self, sid: int) -> None:
        if not self.busy:
            self._analyze(str(sid), after_live=False, show=True)

    def _analyze(self, ref: str, after_live: bool, show: bool) -> None:
        def work():
            from coach_lmu.cli import _analyze_session
            if after_live and not _has_laps(Path(ref)):
                return "empty"
            return _analyze_session(ref)

        self._job(work, lambda res: self.analysis_ready.emit(res, after_live, show), "Analizzo la sessione…", "analysis")

    def _on_analysis(self, res, after_live: bool, show: bool) -> None:
        self._job_done()
        ids = self.sessions.refresh()
        if res == "empty":
            self.status.setText("Sessione chiusa senza nessun giro completo: niente da analizzare.")
            return
        if res is None:
            self.status.setText("Non sono riuscito ad analizzare la sessione. I dettagli sono in crash.log, nella "
                                "cartella dei dati.")
            return
        sid, analysis, _config, coachings = res
        self.result = res
        self.analysis.show_analysis(sid, analysis.keys, coachings)
        ka = _main_key(analysis.keys)
        if ka is not None:
            self.analysis.key_box.setCurrentIndex(analysis.keys.index(ka))
            if ids and sid == ids[0]:
                self.home_result = res
                self.home.show_session(ka, coachings[ka.key.as_id()])
                from coach_lmu.core.analysis import track_id
                self.setup.set_corners(track_id(ka.key), ka.key.track, [(c.number, c.name) for c in ka.corners])
        if after_live or show:
            self._notice = ""
        self.status.setText(self._notice or f"Sessione #{sid} analizzata. In «Ingegnere» trovi su cosa lavorare.")
        self._buttons()
        if show and self.run is None:                        # never steal the page from a running coach
            self.go(ENGINEER if after_live and self._stopped_alone else ANALYSIS)
        else:
            self._refresh_page()

    def _refresh_page(self) -> None:
        """A session was saved: the open page shows it without leaving and coming back."""
        page = self.pages.currentIndex()
        if page in (PROGRESS, SETUP, ENGINEER, STRATEGY):
            self.go(page)

    def _open_home_corner(self, number: int) -> None:
        if self.home_result is None:
            return
        if self.result is not self.home_result:
            self.result = self.home_result
            sid, analysis, _c, coachings = self.result
            self.analysis.show_analysis(sid, analysis.keys, coachings)
            self.analysis.key_box.setCurrentIndex(analysis.keys.index(_main_key(analysis.keys)))
        self.analysis.select_corner(number)
        self.go(ANALYSIS)

    def _rename_corner(self, ka, number: int, name: str) -> None:
        from coach_lmu.core.analysis import track_id
        from coach_lmu.storage.db import Database
        db = Database(paths.database_path())
        try:
            done = db.rename_corner(track_id(ka.key), number, name)
        finally:
            db.close()
        if done and self.result is not None:
            self._analyze(str(self.result[0]), after_live=False, show=True)      # names are used everywhere

    def export_report(self) -> None:
        if self.result is None or self.busy:
            return
        res = self.result

        def work():
            from coach_lmu.cli import write_report
            return write_report(res)[1]

        self._job(work, self.report_ready.emit, "Preparo il report…", "report")

    def _on_report(self, path) -> None:
        self._job_done()
        if path is None:
            self.status.setText("Non sono riuscito a creare il report. I dettagli sono in crash.log.")
            return
        self.status.setText(f"Report salvato: {path}")
        self._open(path)

    @staticmethod
    def _open(path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # -- live --------------------------------------------------------------------
    def start_live(self) -> None:
        if self.run is not None:
            return
        from coach_lmu.ui.live_run import LiveRun
        source = self.source_factory()
        if source is None:
            QMessageBox.warning(self, "Coach LMU", "La lettura da LMU funziona solo su Windows.")
            return
        self.home.hud.arrange.setChecked(False)              # closes the HUD preview
        self._stopped_alone = False
        try:
            self.run = LiveRun(self.load_config(), source, self.settings, self.settings_path, panel=self.home.live)
        except Exception as exc:
            import traceback
            _log_error(traceback.format_exc())
            self.rule.hold()
            why = "non posso scrivere la registrazione: controlla lo spazio sul disco" if isinstance(exc, OSError) else "errore inatteso"
            self.status.setText(f"Coach non avviato: {why}. I dettagli sono in crash.log.")
            self.live_state.setText("○  Coach non avviato")
            self._buttons()
            return
        self.run.done.connect(self._live_done, Qt.ConnectionType.QueuedConnection)
        self.home.set_live(True)
        self.run.overlay.moved.connect(self._hud_moved)
        self.live_state.setText("●  Coach in corso")
        self.status.setText("Torna in LMU e guida. " + (
            "Quando ti fermi ai box salvo tutto da solo." if self._watching and self.settings.auto_start else
            "Quando hai finito, premi «Ferma e analizza».") )
        self.go(HOME)
        self._buttons()
        self.run.start()

    def _live_done(self) -> None:
        run, self.run = self.run, None
        if run is not None:
            run.release()
        self.home.set_live(False)
        self._idle_text()
        self.setup.sync()
        self.home.sync()
        if run is not None and run.out is not None and run.out.exists():
            self._analyze(str(run.out), after_live=True, show=True)
        else:
            self.status.setText("Sessione chiusa senza giri in pista: niente da analizzare.")
            self._buttons()
            if self._quit_when_done:
                QApplication.instance().quit()

    # -- by itself ---------------------------------------------------------------
    def watch(self, reader, team=None) -> None:
        """Look at the game once a second (``reader.read()`` -> Presence) and start/stop the coach.

        ``team.read()`` -> TeamView: the team's car, for the pit wall while somebody else drives.
        """
        self._team_watch = team
        self._watching = True
        self._idle_text()

        failed = {"game": 0, "team": 0}                      # reads in a row

        def look(what: str, read: Callable[[], object]) -> object | None:
            """An error is written once until it goes away, and the next second it is tried again."""
            try:
                seen = read()
            except Exception:
                failed[what] += 1
                if failed[what] == 1:
                    import traceback
                    _log_error(traceback.format_exc())
                return None
            failed[what] = 0
            return seen

        def body() -> None:
            import time
            told = False
            while True:
                seen = look("game", reader.read)
                mates = look("team", team.read) if team is not None and self.settings.wall_on else None
                try:
                    if seen is not None:
                        self.presence.emit(seen)
                    if mates is not None:
                        self.team_seen.emit(mates)
                    if told != (failed["game"] >= _WATCH_TRIES):
                        told = not told
                        self.watch_failing.emit(told)
                except RuntimeError:                         # the window is gone
                    return
                time.sleep(self.watch_every_s)

        threading.Thread(target=body, name="autopilot", daemon=True).start()

    # -- the team's car ----------------------------------------------------------
    def _on_team(self, v) -> None:
        from coach_lmu.coaching.pitwall_it import WallCoach
        from coach_lmu.core.team import TeamWall
        page = self.strategy
        if v.frame is None and not v.cars or not self.settings.wall_on:
            page.team.hide()
            self._idle_text()
            return
        if self._team is None:
            cfg = self.load_config()
            self._team, self._team_coach = TeamWall(page.race, cfg), WallCoach(cfg["pit_wall"])
        self._team.set_race(page.race)
        if page.view.tyres is not None:
            self._team.rain.tyres = page.view.tyres
        if v.frame is None:
            page.team.show_state(None, page.race, v.cars)
            return
        hand = self._team.wall.driver
        now, changed = self._team.update(v.frame, v.speed, v.water, v.compound, v.driving)
        if self._team.wall.driver != hand:
            page.team.driver_changed(self._team.wall.driver)
        if changed:
            says = self._team_coach.on_call(now.call, now.stops)
            paths.append_wall_log(f"squadra guido={v.driving} letti: energia={v.frame.energy:.4f} benzina={v.frame.fuel:.2f}/"
                                  f"{v.frame.fuel_capacity:.1f} gomme={v.compound!r} {now} {says}")
            if says and not v.driving and self.run is None and self.settings.voice and self.settings.pit_wall:
                self._team_say(" ".join(says))
        if v.driving or self.run is not None or v.frame.session < 10:
            page.team.hide()
        else:
            page.team.show_state(now, page.race, v.cars)
        self._idle_text()

    def _team_say(self, text: str) -> None:
        if self._team_audio is None:
            from coach_lmu.ui.audio import QtAudio
            self._team_audio = QtAudio(self.load_config()["hud"], paths.data_dir(), voice=True, voice_name=self.settings.voice_name)
        self._team_audio.set_volumes(self.settings.beep_volume, self.settings.voice_volume)
        self._team_audio.say(text)

    def _team_car(self, name: str) -> None:
        if self._team_watch is not None:
            self._team_watch.wanted = name

    def _on_watch_failing(self, failing: bool) -> None:
        self._watch_failing = failing
        self._idle_text()

    def _idle_text(self) -> None:
        auto = self._watching and self.settings.auto_start
        if self.run is None and not self.strategy.team.isHidden():
            self.live_state.setText("●  Muretto squadra attivo")
        elif self.run is None and auto and self._watch_failing:
            self.live_state.setText("○  Non parto da solo: non riesco a leggere LMU. Premi «Avvia il coach».")
        elif self.run is None:
            self.live_state.setText("○  Coach pronto: parte quando esci dai box" if auto else "○  Coach spento")

    def _on_presence(self, p) -> None:
        self._idle_text()
        what = self.rule.update(p, self.run is not None)
        if not self.settings.auto_start or self._quit_when_done or self._updating:
            return
        if what == START and self.run is None:
            self.start_live()
        elif what == STOP and self.run is not None:
            self._stopped_alone = True
            self.run.stop()

    def find_lost(self) -> None:
        from coach_lmu import recovery
        self._job(lambda: recovery.find(self.run.out if self.run is not None else None), self.lost_found.emit,
                  "Controllo le registrazioni…", "recovery")

    def _on_lost(self, lost) -> None:
        self._job_done()
        self._lost = lost or []
        self.home.show_lost(self._lost)
        if self.run is None:
            self.status.setText(self._notice or "Pronto.")

    def ignore_lost(self) -> None:
        from coach_lmu import recovery
        recovery.ignore([x.path.name for x in self._lost])
        self._lost = []
        self.home.show_lost([])

    def add_lost(self) -> None:
        lost, self._lost = self._lost, []
        self.home.show_lost([])

        def work() -> tuple[int, list]:
            from coach_lmu import recovery
            from coach_lmu.cli import _analyze_session
            failed = []
            for x in lost:                                   # one that fails does not stop the others
                try:
                    if _analyze_session(str(x.path)) is None:
                        failed.append(x)
                except Exception:
                    import traceback
                    _log_error(traceback.format_exc())
                    failed.append(x)
            recovery.ignore([x.path.name for x in lost if x not in failed])      # a failed one is offered again
            return len(lost) - len(failed), failed

        self._job(work, self.lost_added.emit, "Aggiungo le registrazioni…", "recovery")

    def _on_lost_added(self, res) -> None:
        self._job_done()
        n, self._lost = res or (0, [])
        self.home.show_lost(self._lost)
        self.sessions.refresh()
        self._refresh_page()
        self.status.setText(f"Aggiunte {n}. Non sono riuscito ad aggiungere quelle che restano in elenco: i dettagli sono in "
                            "crash.log." if self._lost else
                            "Aggiunta 1 sessione: la trovi in «Sessioni»." if n == 1
                            else f"Aggiunte {n} sessioni: le trovi in «Sessioni».")

    # -- updates ---------------------------------------------------------------
    def check_updates(self, asked: bool = False) -> None:
        """Ask GitHub for a newer version; silent when it was not the user who asked."""
        if asked:
            self.setup.show_update("Controllo…")

        def work() -> None:
            from coach_lmu import updater
            try:
                if not asked:
                    updater.clean(paths.data_dir() / "updates")
                res = updater.check()
            except Exception as exc:
                res = str(exc) if isinstance(exc, updater.UpdateError) else f"errore inatteso ({type(exc).__name__})"
            try:
                self.update_checked.emit(res, asked)
            except RuntimeError:                             # the window is gone
                pass

        threading.Thread(target=work, name="update-check", daemon=True).start()

    def _on_update_checked(self, res, asked: bool) -> None:
        if isinstance(res, str):
            if asked:
                self.setup.show_update(f"Non riesco a controllare: {res}.")
        elif res is None:
            self.setup.show_update(f"Hai già l'ultima versione ({__version__}).")
        else:
            self.new_version = res
            self.setup.show_update(f"È uscita la {res.version} (hai la {__version__}, {res.size / 1e6:.0f} MB). L'app si "
                                   f"chiude, si aggiorna e si riapre da sola. Sessioni e impostazioni restano."
                                   + (f"\n\nNovità:\n{res.notes.strip()}" if res.notes.strip() else ""), res.version)
            self.update_btn.setText(f"Aggiorna\nalla {res.version}")
            self.update_btn.show()
        self._buttons()

    def install_update(self) -> None:
        from coach_lmu import updater
        if self.new_version is None or self._updating or self.run is not None or self.busy:
            return
        if not updater.can_install():
            self.status.setText("L'aggiornamento dall'app funziona solo con Coach LMU installato su Windows.")
            return
        self._updating = True
        self.arrange_hud(False)
        self._buttons()
        self._on_update_progress(0)
        up = self.new_version

        def work() -> None:
            try:
                res = updater.download(up, paths.data_dir() / "updates", self.update_progress.emit)
            except Exception as exc:
                res = str(exc) if isinstance(exc, updater.UpdateError) else f"errore inatteso ({type(exc).__name__})"
            try:
                self.update_downloaded.emit(res)
            except RuntimeError:
                pass

        threading.Thread(target=work, name="update-download", daemon=True).start()

    def _on_update_progress(self, pct: int) -> None:
        self.status.setText(f"Scarico la versione {self.new_version.version}… {pct}%")

    def _on_update_downloaded(self, res) -> None:
        from coach_lmu import updater
        if not isinstance(res, str):
            try:
                updater.launch_installer(res)
                self.status.setText("Installo l'aggiornamento: Coach LMU si riapre da solo.")
                QApplication.instance().quit()
                return
            except OSError as exc:
                res = f"l'installer non parte ({exc})"
        self._updating = False
        self.status.setText(f"Aggiornamento non riuscito: {res}. La versione che hai continua a funzionare.")
        self._buttons()

    # -- progress ----------------------------------------------------------------
    def load_progress(self, key_id: str | None = None) -> None:
        """Compute the trend of ``key_id``; without it, reload the list and show the key driven last."""
        def work():
            from coach_lmu.core.progress import progress
            from coach_lmu.core.reference import RefKey
            from coach_lmu.core.analysis import track_id
            from coach_lmu.storage.db import Database
            db = Database(paths.database_path())
            try:
                keys = db.progress_keys() if key_id is None else None
                wanted = key_id if key_id is not None else keys[0] if keys else None
                if not wanted:
                    return keys, None
                return keys, progress(db.traces_by_session(wanted, warm=True), db.corner_map(track_id(RefKey.from_id(wanted))),
                                      self.load_config())
            finally:
                db.close()

        self._job(work, lambda res: self.progress_ready.emit(*(res or (None, None))), "Calcolo i progressi…", "progress")

    def _on_progress(self, keys, pr) -> None:
        self._job_done()
        if keys is not None:
            self.progress.set_keys(keys)
        if pr is not None:
            self.progress.show_progress(pr, self.run is not None)
        self.status.setText("Pronto.")

    # -- setup trials --------------------------------------------------------------
    def load_setup(self, key_id: str = "", write: Callable[[object], None] | None = None) -> None:
        def work():
            from coach_lmu.storage.db import Database
            from coach_lmu.ui.setup_page import load_view
            db = Database(paths.database_path())
            try:
                if write is not None:
                    write(db)
                return load_view(db, self.load_config(), key_id)
            finally:
                db.close()

        self._job(work, self.setup_ready.emit, "Leggo le prove di assetto…", "setup")

    def _setup_chosen(self, key_id: str, session_id: int, f) -> None:
        import time
        self.load_setup(key_id, lambda db: db.save_setup(session_id, key_id, f.ref, f.setup.to_json(), time.time(), f.raw))

    def download_setup(self, name: str, raw: bytes) -> None:
        """Save a copy of a setup file where the driver wants, never in the game's folder."""
        from pathlib import Path
        from coach_lmu.sources.lmu_setups import in_game_folder
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        chosen, _ = QFileDialog.getSaveFileName(self, "Scarica l'assetto", str(Path(folder) / f"{name}.svm"), "Assetto LMU (*.svm)")
        if not chosen:
            return
        path = Path(chosen)
        if in_game_folder(path):
            self.trials.say("Non scrivo nella cartella del gioco: salvalo altrove, poi copialo tu lì.")
            return
        try:
            path.write_bytes(raw)
        except OSError as exc:
            self.trials.say(f"Non sono riuscito a salvare il file: {exc.strerror or exc}.")
            return
        self.trials.say(f"Salvato in {path}. Per usarlo, copialo nella cartella degli assetti di LMU e caricalo dal garage.")

    def _on_setup(self, view) -> None:
        self._job_done()
        if view is not None:
            self.trials.show_view(view)
        self.status.setText("Pronto." if view is not None else "Non sono riuscito a leggere le prove di assetto. "
                                                                "I dettagli sono in crash.log.")

    # -- the engineer ---------------------------------------------------------------
    def load_engineer(self, key_id: str = "", write: Callable[[object], None] | None = None) -> None:
        def work():
            from coach_lmu import engineer
            from coach_lmu.cli import follows_fastest
            from coach_lmu.storage.db import Database
            db = Database(paths.database_path())
            try:
                if write is not None:
                    write(db)
                return engineer.load(db, self.load_config(), key_id, follows_fastest())
            finally:
                db.close()

        self._job(work, self.engineer_ready.emit, "L'ingegnere guarda i tuoi giri…", "engineer")

    def _start_trial(self, what) -> None:
        from coach_lmu import engineer
        view = self.engineer.view
        self.load_engineer(view.key_id, lambda db: engineer.start(db, view, what))

    def _stop_trial(self, trial_id: int) -> None:
        view = self.engineer.view
        self.load_engineer(view.key_id, lambda db: db.close_trial(trial_id, view.session_id, "stopped", "", "Interrotta da te."))

    def _on_engineer(self, view) -> None:
        self._job_done()
        if view is not None:
            self.engineer.show_view(view)
        self.status.setText("Pronto." if view is not None else "L'ingegnere non riesce a leggere i giri. I dettagli sono in crash.log.")

    # -- the endurance plan -----------------------------------------------------------
    def load_strategy(self, key_id: str = "") -> None:
        def work():
            from coach_lmu import strategy
            from coach_lmu.storage.db import Database
            db = Database(paths.database_path())
            try:
                return strategy.load(db, self.load_config(), key_id)
            finally:
                db.close()

        self._job(work, self.strategy_ready.emit, "Misuro i tuoi consumi…", "strategy")

    def _on_strategy(self, view) -> None:
        self._job_done()
        if view is not None:
            self.strategy.show_view(view)
        self.status.setText("Pronto." if view is not None else "Non riesco a leggere i consumi: i valori restano quelli scritti. "
                                                                "I dettagli sono in crash.log.")

    # -- diagnosis -------------------------------------------------------------
    def run_diagnose(self) -> None:
        if sys.platform != "win32":
            QMessageBox.information(self, "Coach LMU", "La verifica legge la memoria condivisa di LMU: "
                                                       "funziona solo su Windows.")
            return
        seconds, lead = 15.0, self.diagnose_lead_s

        def work():
            import time as _time
            from coach_lmu.cli import run_diagnose_to_file
            _time.sleep(lead)
            try:
                return run_diagnose_to_file(seconds, dump=True)
            except Exception as exc:
                return f"{type(exc).__name__}: {exc}"

        self._job(work, self.diagnose_done.emit,
                  f"Torna subito in LMU e guida: la verifica parte tra {lead:.0f} s e dura {seconds:.0f} s. "
                  f"Fai almeno una frenata forte.", "diagnose")

    def _on_diagnose(self, res) -> None:
        self._job_done()
        if res is None or isinstance(res, str):
            self.status.setText(f"Verifica non riuscita: {res or 'dettagli in crash.log'}")
            return
        ok, text, report = res
        self.status.setText(("Connessione a LMU riuscita." if ok else "Verifica con problemi.")
                            + f" Report salvato in {report}")
        dlg = QDialog(self)
        dlg.setWindowTitle("Verifica connessione a LMU")
        dl = QVBoxLayout(dlg)
        box = QPlainTextEdit(text)
        box.setReadOnly(True)
        box.setFont(QFont("Consolas", 9))
        dl.addWidget(box)
        dl.addWidget(label(f"Salvato in {report}", "muted", wrap=True))
        dlg.resize(760, 520)
        dlg.show()
        self._diag_dialog = dlg

    def closeEvent(self, event) -> None:
        """Closing during a session ends it and analyzes it first: no lap is lost."""
        self.arrange_hud(False)
        if self.run is not None or self.busy:
            self._quit_when_done = True
            if self.run is not None:
                self.run.stop()
        else:
            QApplication.instance().quit()
        super().closeEvent(event)


_WATCH_TRIES = 5                                        # failed looks at the game in a row before it is said


def _main_key(keys):
    """The car/track/conditions with most valid laps in the session."""
    return max(keys, key=lambda k: (k.reference is not None, k.n_valid_session, len(k.laps)), default=None)


def _has_laps(path: Path) -> bool:
    """A live run worth analyzing: the game was on track and at least one lap was completed."""
    from coach_lmu.core.session_summary import summarize
    from coach_lmu.storage.recording import RecordingError, RecordingReader
    try:
        with RecordingReader(path) as events:
            summary = summarize(events)
        return bool(summary.sessions and summary.laps)
    except (OSError, RecordingError):
        return False


def _log_error(text: str) -> Path | None:
    return paths.append_crash_log(text)
