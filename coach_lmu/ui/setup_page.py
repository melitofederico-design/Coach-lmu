"""The setup page: a symptom, one change to try, and whether it worked."""

from __future__ import annotations

from dataclasses import dataclass, field

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coach_lmu.coaching import setup_advice as A
from coach_lmu.core.reference import RefKey
from coach_lmu.core.setup import Tyre, Verdict, tyres, verdict
from coach_lmu.ui.widgets import ChipChoice, card, clear, label


@dataclass
class Trial:
    no: int
    change_id: str
    verdict: Verdict
    reverted: bool = False


def judge(rows, sessions, cfg: dict) -> list[Trial]:
    """Each change against the laps driven just before it with the setup it started from."""
    trials: list[Trial] = []
    base: list = []                                      # last session driven with the setup in use
    before_last: list = []
    for i, r in enumerate(rows):
        start = rows[i - 1]["after_session"] if i else 0
        end = rows[i + 1]["after_session"] if i + 1 < len(rows) else 1 << 62
        base = ([s[2] for s in sessions if start < s[0] <= r["after_session"]] or [base])[-1]
        if r["change_id"] == A.REVERT:
            base = before_last
            if trials:
                trials[-1].reverted = True
            continue
        before_last = base
        after = [t for s in sessions if r["after_session"] < s[0] <= end for t in s[2]]
        trials.append(Trial(r["id"], r["change_id"], verdict(base, after, cfg)))
    return trials


@dataclass
class SetupView:
    keys: list[str]
    key_id: str = ""
    trials: list[Trial] = field(default_factory=list)      # oldest first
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
    trials = judge(db.setup_changes(key_id), sessions, cfg["setup"])
    found: list[Tyre] = []
    row = db.session(sessions[-1][0])
    try:
        found = tyres(read_all(Path(row["recording_path"]))[1], cfg["setup"])
    except (OSError, RecordingError):
        pass                                             # the recording was moved or deleted
    return SetupView(keys, key_id, trials, found)


class SetupPage(QWidget):
    key_requested = Signal(str)
    trial_started = Signal(str, str, str, str)           # key, behaviour, phase, change
    trial_removed = Signal(str, int)

    def __init__(self) -> None:
        super().__init__()
        self.view = SetupView([])
        self.skipped: set[str] = set()
        self.offer: A.Change | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(14)
        lay.addWidget(label("Assetto", "h1"))
        self.key_box = QComboBox()
        self.key_box.currentIndexChanged.connect(lambda _i: self.key_requested.emit(self.key_box.currentData() or ""))
        lay.addWidget(self.key_box)
        self.empty = label("Serve almeno un giro valido: poi potrai provare una modifica alla volta.", wrap=True)
        lay.addWidget(self.empty)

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
        al.addWidget(label("È una regola generale, non una misura della tua auto: cambia solo questo e decidono i tuoi "
                           "tempi. Se la tua auto non ha questa regolazione, passa alla prossima.", "muted", wrap=True))
        row = QHBoxLayout()
        self.try_btn = QPushButton("Ho fatto questa modifica")
        self.try_btn.setObjectName("primary")
        self.try_btn.clicked.connect(self._start)
        self.skip_btn = QPushButton("Proponi un'altra")
        self.skip_btn.clicked.connect(self._skip)
        row.addWidget(self.try_btn)
        row.addWidget(self.skip_btn)
        row.addStretch(1)
        al.addLayout(row)
        lay.addWidget(self.ask_card)

        self.trial_card, tl = card()
        tl.addWidget(label("MODIFICHE PROVATE", "kicker"))
        self.trial_rows = QVBoxLayout()
        tl.addLayout(self.trial_rows)
        lay.addWidget(self.trial_card)

        from coach_lmu.ui.pages import table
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
        for w, on in ((self.key_box, v.keys), (self.empty, not v.keys), (self.ask_card, v.keys),
                      (self.trial_card, v.trials), (self.tyre_card, v.tyres)):
            w.setVisible(bool(on))
        self._trials()
        self._tyres()
        self._offer()

    def _trials(self) -> None:
        clear(self.trial_rows)
        for n, tr in enumerate(reversed(self.view.trials)):
            c = A.change(tr.change_id)
            row = QHBoxLayout()
            text = QVBoxLayout()
            text.addWidget(label(c.text if c else tr.change_id, "h2" if n == 0 else "", wrap=True))
            text.addWidget(label(A.verdict_text(tr.verdict) + (" Sei tornato al valore di prima." if tr.reverted else ""),
                                 "" if n == 0 else "muted", wrap=True))
            row.addLayout(text, 1)
            if n == 0:
                if not tr.reverted and tr.verdict.kind in ("worse", "unclear", "fuel", "no_base"):
                    back = QPushButton("Sono tornato a prima")
                    back.clicked.connect(lambda _=False: self.trial_started.emit(self.view.key_id, "", "", A.REVERT))
                    row.addWidget(back)
                undo = QPushButton("Cancella questa prova")
                undo.clicked.connect(lambda _=False, i=tr.no: self.trial_removed.emit(self.view.key_id, i))
                row.addWidget(undo)
            self.trial_rows.addLayout(row)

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

    @property
    def waiting(self) -> bool:
        t = self.view.trials
        return bool(t) and t[-1].verdict.kind == "waiting" and not t[-1].reverted

    def _offer(self) -> None:
        b, ph = self.behaviour.value(), self.phase.value()
        self.phase.setVisible(A.needs_phase(b))
        failed = {t.change_id for t in self.view.trials if t.verdict.kind in ("worse", "unclear")}
        self.offer = A.suggest(b, ph, failed | self.skipped)
        if self.waiting:
            self.offer = None
            self.title.setText("Prima finisci la prova in corso")
            self.why.setText("Se cambi due cose insieme non sai quale ha funzionato.")
        elif self.view.trials and self.view.trials[-1].verdict.kind == "worse" and not self.view.trials[-1].reverted:
            self.offer = None
            self.title.setText("Prima torna al valore di prima")
            self.why.setText("L'ultima modifica ti ha rallentato: quando l'hai annullata, premi «Sono tornato a prima».")
        elif self.offer is None:
            self.title.setText("Non ho altre modifiche da proporre per questo problema")
            self.why.setText("Quelle che conosco le hai già provate o scartate: può dipendere dalla guida. Guarda Analisi.")
        else:
            self.title.setText(self.offer.text)
            self.why.setText(self.offer.why)
        self.try_btn.setEnabled(self.offer is not None)
        self.skip_btn.setEnabled(self.offer is not None)

    def _asked(self, _key: str) -> None:
        self.skipped.clear()
        self._offer()

    def _skip(self) -> None:
        if self.offer is not None:
            self.skipped.add(self.offer.id)
            self._offer()

    def _start(self) -> None:
        if self.offer is not None:
            b = self.behaviour.value()
            self.trial_started.emit(self.view.key_id, b, self.phase.value() if A.needs_phase(b) else "", self.offer.id)
