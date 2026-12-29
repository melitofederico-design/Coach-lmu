"""Main window of the desktop app: start the live coach, sessions and reports, diagnosis, settings."""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel, QMainWindow, QMessageBox,
                               QPlainTextEdit, QPushButton, QSlider, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from coach_lmu import __version__
from coach_lmu.sources.base import TelemetrySource
from coach_lmu.storage import paths
from coach_lmu.ui.overlay import FULLSCREEN_NOTE, OverlaySettings

SourceFactory = Callable[[], TelemetrySource | None]
COLUMNS = ["#", "Data", "Pista", "Auto", "Giri", "Migliore"]


def fmt_lap(seconds: float | None) -> str:
    if not seconds or seconds <= 0:
        return "–"
    m, s = divmod(seconds, 60.0)
    return f"{int(m)}:{s:06.3f}"


class MainWindow(QMainWindow):
    report_ready = Signal(object, bool)      # (sid, Path) | None, after_live
    diagnose_done = Signal(object)           # (ok, text, report path) | str error

    def __init__(self, load_config: Callable[[], dict], settings: OverlaySettings, settings_path: Path | None,
                 source_factory: SourceFactory) -> None:
        super().__init__()
        self.load_config, self.settings, self.settings_path = load_config, settings, settings_path
        self.source_factory = source_factory
        self.run = None
        self.busy = False
        self.diagnose_lead_s = 10.0          # time to switch back to the game before sampling
        self.setWindowTitle("Coach LMU")
        self.resize(820, 640)
        self.report_ready.connect(self._on_report, Qt.ConnectionType.QueuedConnection)
        self.diagnose_done.connect(self._on_diagnose, Qt.ConnectionType.QueuedConnection)

        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(18, 14, 18, 12)
        title = QLabel("Coach LMU")
        title.setStyleSheet("font-size: 22pt; font-weight: bold")
        sub = QLabel("Il tuo coach per Le Mans Ultimate, basato sui tuoi giri migliori.")
        sub.setStyleSheet("color: #a0a5af")
        lay.addWidget(title)
        lay.addWidget(sub)

        row = QHBoxLayout()
        self.start_btn = QPushButton("Avvia il coach live")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start_live)
        self.diag_btn = QPushButton("Verifica connessione a LMU")
        self.diag_btn.clicked.connect(self.run_diagnose)
        row.addWidget(self.start_btn)
        row.addWidget(self.diag_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.status = QLabel("Pronto. Avvia LMU, entra in pista e premi «Avvia il coach live».")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        box = QGroupBox("Sessioni")
        bl = QVBoxLayout(box)
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self.open_report())
        bl.addWidget(self.table)
        br = QHBoxLayout()
        self.report_btn = QPushButton("Apri il report")
        self.report_btn.setEnabled(False)
        self.report_btn.clicked.connect(self.open_report)
        folder = QPushButton("Apri la cartella dei dati")
        folder.clicked.connect(lambda: self._open(paths.data_dir()))
        br.addWidget(self.report_btn)
        br.addStretch(1)
        br.addWidget(folder)
        bl.addLayout(br)
        lay.addWidget(box, 1)

        sbox = QGroupBox("Impostazioni")
        form = QFormLayout(sbox)
        self.voice = QCheckBox("Consigli vocali sui rettilinei")
        self.audio_only = QCheckBox("Solo audio, per la VR (niente overlay)")
        self.reaction = QDoubleSpinBox()
        self.reaction.setRange(0.0, 0.6)
        self.reaction.setSingleStep(0.05)
        self.reaction.setSuffix(" s")
        self.voice_combo = QComboBox()
        self.voice_test = QPushButton("Prova la voce")
        self.voice_test.clicked.connect(self.test_voice)
        self._fill_voices()
        voice_row = QHBoxLayout()
        voice_row.addWidget(self.voice_combo, 1)
        voice_row.addWidget(self.voice_test)
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(20, 100)
        self.scale = QSlider(Qt.Orientation.Horizontal)
        self.scale.setRange(60, 200)
        form.addRow(self.voice)
        form.addRow("Voce", voice_row)
        form.addRow(self.audio_only)
        form.addRow("Anticipo del beep (tempo di reazione)", self.reaction)
        form.addRow("Opacità dell'overlay", self.opacity)
        form.addRow("Dimensione dell'overlay", self.scale)
        lay.addWidget(sbox)
        self._sync_controls()
        for w in (self.voice, self.audio_only):
            w.toggled.connect(self._settings_changed)
        self.reaction.valueChanged.connect(self._settings_changed)
        self.voice_combo.currentIndexChanged.connect(self._settings_changed)
        self.opacity.valueChanged.connect(self._settings_changed)
        self.scale.valueChanged.connect(self._settings_changed)

        note = QLabel(FULLSCREEN_NOTE)
        note.setWordWrap(True)
        note.setStyleSheet("color: #d08a20")
        lay.addWidget(note)
        foot = QLabel(f"versione {__version__} · dati solo su questo PC: {paths.data_dir()}")
        foot.setStyleSheet("color: #6b707a; font-size: 8pt")
        lay.addWidget(foot)
        self.setCentralWidget(root)
        self.refresh_sessions()

    # -- settings --------------------------------------------------------------
    def _fill_voices(self) -> None:
        from coach_lmu.ui.audio import italian_voices
        self._test_audio = None
        self.voice_combo.blockSignals(True)
        self.voice_combo.clear()
        self.voice_combo.addItem("Automatica (la più naturale installata)", "")
        for o in italian_voices():
            self.voice_combo.addItem(o.label, o.key)
        i = self.voice_combo.findData(self.settings.voice_name)
        self.voice_combo.setCurrentIndex(max(i, 0))
        self.voice_combo.blockSignals(False)

    def test_voice(self) -> None:
        """Speak a sample advice with the selected voice."""
        from coach_lmu.ui.audio import SAMPLE_TEXT, QtAudio
        self._test_audio = QtAudio(self.load_config()["hud"], paths.data_dir(), voice=True,
                                   voice_name=self.settings.voice_name)
        if self._test_audio.voice_available:
            self._test_audio.say(SAMPLE_TEXT)
        self.status.setText(f"Voce: {self._test_audio.voice_status}")

    def _sync_controls(self) -> None:
        s = self.settings
        for w, v in ((self.voice, s.voice), (self.audio_only, s.audio_only)):
            w.blockSignals(True)
            w.setChecked(v)
            w.blockSignals(False)
        for w, v in ((self.reaction, s.reaction_time_s), (self.opacity, int(s.opacity * 100)),
                     (self.scale, int(s.scale * 100))):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)

    def _settings_changed(self, *_args) -> None:
        s = self.settings
        s.voice, s.audio_only = self.voice.isChecked(), self.audio_only.isChecked()
        s.reaction_time_s = round(self.reaction.value(), 2)
        s.voice_name = self.voice_combo.currentData() or ""
        s.opacity, s.scale = self.opacity.value() / 100, self.scale.value() / 100
        if self.settings_path is not None:
            s.save(self.settings_path)

    # -- sessions --------------------------------------------------------------
    def refresh_sessions(self) -> None:
        from coach_lmu.storage.db import Database
        db = Database(paths.database_path())
        try:
            rows = []
            for row in reversed(db.sessions()):                   # newest first
                laps = db.laps(row["id"])
                best = min((lap["lap_time"] for lap in laps if not lap["invalidated"] and lap["lap_time"] > 0),
                           default=None)
                rows.append((row["id"], str(row["recorded_at"])[:16], row["track_name"], row["vehicle_name"],
                             str(len(laps)), fmt_lap(best)))
        finally:
            db.close()
        self.table.setRowCount(len(rows))
        for r, values in enumerate(rows):
            for c, v in enumerate(values):
                item = QTableWidgetItem(str(v))
                item.setData(Qt.ItemDataRole.UserRole, values[0])
                self.table.setItem(r, c, item)
        if not rows:
            self.status.setText("Nessuna sessione ancora: avvia il coach live e fai qualche giro.")
        self._selection_changed()

    def selected_session(self) -> int | None:
        items = self.table.selectedItems()
        return int(items[0].data(Qt.ItemDataRole.UserRole)) if items else None

    def _selection_changed(self) -> None:
        self.report_btn.setEnabled(self.selected_session() is not None and not self.busy)

    def _set_busy(self, busy: bool, text: str | None = None) -> None:
        self.busy = busy
        self.start_btn.setEnabled(not busy and self.run is None)
        self.diag_btn.setEnabled(not busy and self.run is None)
        self._selection_changed()
        if text:
            self.status.setText(text)

    # -- reports ---------------------------------------------------------------
    def open_report(self) -> None:
        sid = self.selected_session()
        if sid is None or self.busy:
            return
        self._report_job(str(sid), after_live=False)

    def _report_job(self, ref: str, after_live: bool) -> None:
        self._set_busy(True, "Analizzo la sessione e preparo il report…")

        def job() -> None:
            from coach_lmu.cli import make_report
            if after_live and not _has_laps(Path(ref)):
                self.report_ready.emit("empty", after_live)
                return
            try:
                res = make_report(ref)
            except Exception:                                    # shown to the user, details in crash.log
                import traceback
                _log_error(traceback.format_exc())
                res = None
            self.report_ready.emit(res, after_live)

        threading.Thread(target=job, name="report", daemon=True).start()

    def _on_report(self, res, after_live: bool) -> None:
        self._set_busy(False)
        self.refresh_sessions()
        if res == "empty":
            self.status.setText("Sessione chiusa senza nessun giro completo: niente da analizzare.")
            return
        if res is None:
            self.status.setText("Non sono riuscito ad analizzare la sessione.")
            if not after_live:
                QMessageBox.warning(self, "Coach LMU", "Non sono riuscito a creare il report di questa sessione.")
            return
        sid, path = res
        self.status.setText(f"Sessione #{sid} analizzata. Report: {path}")
        if after_live:
            ans = QMessageBox.question(self, "Coach LMU",
                                       f"Sessione #{sid} salvata e analizzata.\nVuoi aprire il report con i "
                                       f"consigli e il piano per la prossima sessione?")
            if ans != QMessageBox.StandardButton.Yes:
                return
        self._open(path)

    @staticmethod
    def _open(path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # -- live --------------------------------------------------------------------
    def start_live(self) -> None:
        if self.run is not None or self.busy:
            return
        from coach_lmu.ui.live_run import LiveRun
        source = self.source_factory()
        if source is None:
            QMessageBox.warning(self, "Coach LMU", "La lettura da LMU funziona solo su Windows.")
            return
        self.run = LiveRun(self.load_config(), source, self.settings, self.settings_path)
        self.run.done.connect(self._live_done, Qt.ConnectionType.QueuedConnection)
        self._set_busy(False, "Coach live in corso: usa la finestra piccola «Coach LMU» per terminare.")
        self.hide()
        self.run.start()

    def _live_done(self) -> None:
        run, self.run = self.run, None
        self._sync_controls()
        self.show()
        self.raise_()
        if run is not None and run.out is not None and run.out.exists():
            self._report_job(str(run.out), after_live=True)
        else:
            self._set_busy(False, "Sessione chiusa senza giri in pista: niente da analizzare.")

    # -- diagnosis -------------------------------------------------------------
    def run_diagnose(self) -> None:
        if sys.platform != "win32":
            QMessageBox.information(self, "Coach LMU", "La verifica legge la memoria condivisa di LMU: "
                                                       "funziona solo su Windows.")
            return
        seconds, lead = 15.0, self.diagnose_lead_s
        self._set_busy(True, f"Torna subito in LMU e guida: la verifica parte tra {lead:.0f} s e dura "
                             f"{seconds:.0f} s (con LMU in secondo piano il gioco rallenta e i dati non sono "
                             f"quelli veri). Fai almeno una frenata forte.")

        def job() -> None:
            import time as _time
            from coach_lmu.cli import run_diagnose_to_file
            _time.sleep(lead)
            try:
                res = run_diagnose_to_file(seconds, dump=True)
            except Exception as exc:
                res = f"{type(exc).__name__}: {exc}"
            self.diagnose_done.emit(res)

        threading.Thread(target=job, name="diagnose", daemon=True).start()

    def _on_diagnose(self, res) -> None:
        self._set_busy(False)
        if isinstance(res, str):
            self.status.setText(f"Verifica non riuscita: {res}")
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
        dl.addWidget(QLabel(f"Salvato in {report}: mandamelo se qualcosa non torna."))
        dlg.resize(760, 520)
        dlg.show()
        self._diag_dialog = dlg

    def closeEvent(self, event) -> None:
        if self.run is not None:
            self.run.stop()
        from PySide6.QtWidgets import QApplication
        QApplication.instance().quit()
        super().closeEvent(event)


def _has_laps(path: Path) -> bool:
    """A live run worth analyzing: the game was on track and at least one lap was completed."""
    from coach_lmu.core.session_summary import summarize
    from coach_lmu.storage.recording import RecordingError, read_all
    try:
        summary = summarize(read_all(path)[1])
        return bool(summary.sessions and summary.laps)
    except (OSError, RecordingError):
        return False


def _log_error(text: str) -> Path | None:
    return paths.append_crash_log(text)
