"""The setup page: the driver's own setup, one change to try, what was changed and whether it worked."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coach_lmu.coaching import setup_advice as A
from coach_lmu.core.carsetup import NAMES, CarSetup, differences, uneven
from coach_lmu.core.reference import RefKey
from coach_lmu.core.setup import Tyre, tyres
from coach_lmu.setup_history import Trial, for_car, trials
from coach_lmu.sources.lmu_setups import SavedSetup, saved_setups, setups_dir
from coach_lmu.ui.widgets import ChipChoice, card, clear, label


@dataclass
class SetupView:
    keys: list[str]
    key_id: str = ""
    folder_found: bool = False
    files: list[SavedSetup] = field(default_factory=list)         # the driver's files for this car
    session_id: int = 0                                          # the last session of this key ...
    used_ref: str = ""                                           # ... and the setup it was driven with
    used: CarSetup | None = None
    trials: list[Trial] = field(default_factory=list)            # oldest first
    tyres: list[Tyre] = field(default_factory=list)


def load_view(db, cfg: dict, key_id: str = "") -> SetupView:
    """Everything the page shows for one key (default: the one driven last). Reads files: not for the GUI thread."""
    from pathlib import Path
    from coach_lmu.storage.recording import RecordingError, read_all
    keys = db.progress_keys()
    if not keys:
        return SetupView([])
    key_id = key_id if key_id in keys else keys[0]
    sessions = db.traces_by_session(key_id)
    last = sessions[-1][0]
    rows = {r["session_id"]: r for r in db.setups_used(key_id)}
    setups = {sid: CarSetup.from_json(r["data"]) for sid, r in rows.items()}
    v = SetupView(keys, key_id, setups_dir() is not None, for_car(RefKey.from_id(key_id), saved_setups()), last,
                  rows[last]["ref"] if last in rows else "", setups.get(last), trials(sessions, setups, cfg["setup"]))
    try:
        v.tyres = tyres(read_all(Path(db.session(last)["recording_path"]))[1], cfg["setup"])
    except (OSError, RecordingError):
        pass                                             # the recording was moved or deleted
    return v


class SetupPage(QWidget):
    key_requested = Signal(str)
    setup_chosen = Signal(str, int, object)              # key, session, SavedSetup

    def __init__(self) -> None:
        from coach_lmu.ui.pages import table
        super().__init__()
        self.view = SetupView([])
        self.skipped: set[tuple[str, int]] = set()
        self.offer: A.Change | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(14)
        lay.addWidget(label("Assetto", "h1"))
        self.key_box = QComboBox()
        self.key_box.currentIndexChanged.connect(lambda _i: self.key_requested.emit(self.key_box.currentData() or ""))
        lay.addWidget(self.key_box)
        self.empty = label("", wrap=True)
        lay.addWidget(self.empty)

        self.file_card, fl = card()
        fl.addWidget(label("ASSETTO USATO NELL'ULTIMA SESSIONE", "kicker"))
        self.file_box = QComboBox()
        self.file_box.activated.connect(self._chosen)
        fl.addWidget(self.file_box)
        fl.addWidget(label("LMU non dice quale assetto è caricato: se non è questo, scegli quello giusto. "
                           "Dopo ogni modifica salva l'assetto nel gioco, altrimenti l'app non la vede.", "muted", wrap=True))
        self.uneven = label("", wrap=True)
        fl.addWidget(self.uneven)
        lay.addWidget(self.file_card)

        self.ask_card, al = card()
        al.addWidget(label("COSA FA L'AUTO?", "kicker"))
        self.behaviour = ChipChoice(list(A.BEHAVIOURS), "under", self._asked)
        self.phase = ChipChoice(list(A.PHASES), "entry", self._asked)
        al.addWidget(self.behaviour)
        al.addWidget(self.phase)
        self.title = label("", "h2", wrap=True)
        self.why = label("", wrap=True)
        al.addSpacing(6)
        al.addWidget(self.title)
        al.addWidget(self.why)
        al.addWidget(label("Il valore è quello del tuo file; la direzione è una regola generale. Cambia solo questo, salva "
                           "l'assetto e guida almeno 3 giri validi: decidono i tuoi tempi. Se nel gioco la regolazione è già al massimo, "
                           "passa alla prossima.", "muted", wrap=True))
        row = QHBoxLayout()
        self.skip_btn = QPushButton("Proponi un'altra")
        self.skip_btn.clicked.connect(self._skip)
        row.addWidget(self.skip_btn)
        row.addStretch(1)
        al.addLayout(row)
        lay.addWidget(self.ask_card)

        self.trial_card, tl = card()
        tl.addWidget(label("COSA HAI CAMBIATO", "kicker"))
        self.trial_rows = QVBoxLayout()
        tl.addLayout(self.trial_rows)
        lay.addWidget(self.trial_card)

        self.compare_card, cl = card()
        cl.addWidget(label("CONFRONTA DUE ASSETTI", "kicker"))
        row = QHBoxLayout()
        self.a_box, self.b_box = QComboBox(), QComboBox()
        for b in (self.a_box, self.b_box):
            b.activated.connect(lambda _i: self._compare())
            row.addWidget(b, 1)
        cl.addLayout(row)
        self.same = label("Nessuna differenza nelle regolazioni.", "muted")
        cl.addWidget(self.same)
        self.diff_table = table(["Regolazione", "Primo", "Secondo"], (0,))
        self.diff_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        cl.addWidget(self.diff_table)
        lay.addWidget(self.compare_card)

        self.tyre_card, yl = card()
        yl.addWidget(label("GOMME · MEDIE DELL'ULTIMA SESSIONE", "kicker"))
        self.table = table(["Gomma", "Interno", "Centro", "Esterno", "Pressione", "Usura al giro"], (0,))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setMinimumHeight(190)
        yl.addWidget(self.table)
        yl.addWidget(label("Valori letti da LMU, ancora da verificare in pista: per ora non cambiano il consiglio.",
                           "muted", wrap=True))
        lay.addWidget(self.tyre_card)
        lay.addStretch(1)
        self.show_view(self.view)

    # -- content -----------------------------------------------------------------
    def show_view(self, v: SetupView) -> None:
        if v.key_id != self.view.key_id:
            self.skipped.clear()
        self.view = v
        self.key_box.blockSignals(True)
        self.key_box.clear()
        for k in v.keys:
            self.key_box.addItem(RefKey.from_id(k).as_text(), k)
        self.key_box.setCurrentIndex(max(0, self.key_box.findData(v.key_id)))
        self.key_box.blockSignals(False)
        if not v.keys:
            self.empty.setText("Serve almeno un giro valido: poi potrai lavorare sull'assetto.")
        elif not v.folder_found:
            self.empty.setText("Non trovo la cartella degli assetti di LMU su questo PC.")
        elif not v.files:
            self.empty.setText("Non trovo assetti salvati per quest'auto: salvane uno nel gioco e riapri questa pagina.")
        for w, on in ((self.key_box, v.keys), (self.empty, not v.files), (self.file_card, v.files),
                      (self.ask_card, v.used), (self.trial_card, v.trials), (self.compare_card, len(v.files) > 1),
                      (self.tyre_card, v.tyres)):
            w.setVisible(bool(on))
        self._files()
        self._trials()
        self._compare()
        self._tyres()
        self._offer()

    def _files(self) -> None:
        v = self.view
        for box in (self.file_box, self.a_box, self.b_box):
            box.clear()
            for i, f in enumerate(v.files):
                box.addItem(f"{f.name}  ·  {f.folder}", i)
        at = next((i for i, f in enumerate(v.files) if f.ref == v.used_ref), -1)
        self.file_box.setPlaceholderText(v.used_ref or "Scegli il tuo assetto")
        self.file_box.setCurrentIndex(at)
        self.b_box.setCurrentIndex(max(0, at))
        self.a_box.setCurrentIndex(1 if max(0, at) == 0 and len(v.files) > 1 else 0)
        odd = uneven(v.used) if v.used else []
        self.uneven.setVisible(bool(odd))
        self.uneven.setText("Sinistra e destra diverse, controlla che sia voluto:\n" + "\n".join(odd))

    def _chosen(self, i: int) -> None:
        if 0 <= i < len(self.view.files):
            self.setup_chosen.emit(self.view.key_id, self.view.session_id, self.view.files[i])

    def _trials(self) -> None:
        clear(self.trial_rows)
        for n, tr in enumerate(reversed(self.view.trials)):
            self.trial_rows.addWidget(label(A.changes_text(tr.changes), "" if n == 0 else "muted", wrap=True))
            text = A.verdict_text(tr.verdict)
            if len(tr.changes) > 1:
                text += " Hai cambiato più cose insieme: il risultato vale per tutte, non per una sola."
            self.trial_rows.addWidget(label(text, "h2" if n == 0 else "muted", wrap=True))
            self.trial_rows.addSpacing(8)

    def _compare(self) -> None:
        from coach_lmu.ui.pages import item
        f, a, b = self.view.files, self.a_box.currentIndex(), self.b_box.currentIndex()
        diffs = differences(f[a].setup, f[b].setup) if a >= 0 and b >= 0 else []
        self.same.setVisible(not diffs)
        self.diff_table.setVisible(bool(diffs))
        self.diff_table.setRowCount(len(diffs))
        for r, d in enumerate(diffs):
            for c, text in enumerate((NAMES[d.field], d.before.label, d.after.label)):
                self.diff_table.setItem(r, c, item(text, c > 0))
        self.diff_table.setFixedHeight(42 + 36 * len(diffs))

    def _tyres(self) -> None:
        from coach_lmu.ui.pages import item
        num = lambda x, unit, d=0: "–" if x is None else f"{x:.{d}f} {unit}".replace(".", ",")
        self.table.setRowCount(len(self.view.tyres))
        for r, t in enumerate(self.view.tyres):
            worn = None if t.wear_per_lap is None else t.wear_per_lap * 100
            cells = (t.wheel, num(t.inside, "°C"), num(t.middle, "°C"), num(t.outside, "°C"), num(t.pressure, "kPa"),
                     num(worn, "%", 2))
            for i, text in enumerate(cells):
                self.table.setItem(r, i, item(text, i > 0))

    def _offer(self) -> None:
        b, ph = self.behaviour.value(), self.phase.value()
        self.phase.setVisible(A.needs_phase(b))
        v = self.view
        self.offer = None
        last = v.trials[-1].verdict.kind if v.trials else ""
        if last == "waiting":
            self.title.setText("Prima finisci la prova in corso")
            self.why.setText(A.verdict_text(v.trials[-1].verdict))
        elif v.used is not None:
            failed = {(t.changes[0].field, t.changes[0].step) for t in v.trials
                      if len(t.changes) == 1 and t.verdict.kind in ("worse", "unclear")}
            labels = {(f, x.index): x.label for s in v.files if s.setup.car == v.used.car
                      for f, x in s.setup.values.items() if x.index == x.right}
            self.offer = A.suggest(v.used, b, ph, failed | self.skipped, labels)
            if self.offer is None:
                self.title.setText("Non ho altre modifiche da proporre per questo problema")
                self.why.setText("Quelle che la tua auto permette le hai già provate o scartate: può dipendere dalla guida. "
                                 "Guarda Analisi.")
            else:
                self.title.setText(self.offer.text)
                self.why.setText(self.offer.why)
        self.skip_btn.setEnabled(self.offer is not None)

    def _asked(self, _key: str) -> None:
        self.skipped.clear()
        self._offer()

    def _skip(self) -> None:
        if self.offer is not None:
            self.skipped.add(self.offer.id)
            self._offer()
