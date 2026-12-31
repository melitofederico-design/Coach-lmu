"""The setup page: what the laps show, one change of the driver's setup to try, and whether it worked."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coach_lmu.coaching import setup_advice as A
from coach_lmu.core import balance as B
from coach_lmu.core import track
from coach_lmu.core.carsetup import NAMES, CarSetup, uneven
from coach_lmu.core.reference import RefKey
from coach_lmu.core.setup import Facts, Tyre, car_data, carcass_window, own_window
from coach_lmu.setup_history import BestLap, Trial, add_heat, best_lap, for_car, keep_files, trials
from coach_lmu.sources.lmu_setups import SavedSetup, saved_setups, setups_dir
from coach_lmu.ui.charts import EmptyState
from coach_lmu.ui.widgets import ChipChoice, card, clear, label


_OLD_READS = 2                   # older recordings read at each visit of the page: each takes seconds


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
    facts: Facts | None = None                                   # ABS, traction control, wear, carcass, heights
    car_class: str = ""
    window: tuple[float, float] | None = None                    # indicative carcass temperature, dry only
    measured: bool = False                                       # the laps of that session follow the formula
    seen: list[B.Finding] = field(default_factory=list)          # the problems in them, the car's own first
    small_effect: float = 0.0
    best: BestLap | None = None
    cfg: dict = field(default_factory=dict)                      # the [setup] section
    track: dict = field(default_factory=dict)                    # usual conditions of the last session
    laps_used: tuple[int, int] = (0, 0)                          # laps driven in them, all valid laps


def load_view(db, cfg: dict, key_id: str = "", with_tyres: bool = True) -> SetupView:
    """Everything the page shows for one key (default: the one driven last). Reads files: not for the GUI thread."""
    from pathlib import Path
    from coach_lmu.core.analysis import track_id
    from coach_lmu.core.laps import counted
    from coach_lmu.storage.recording import RecordingError, RecordingReader
    keys = db.progress_keys()
    if not keys:
        return SetupView([])
    key_id = key_id if key_id in keys else keys[0]
    everything = db.traces_by_session(key_id, warm=True)                 # a record counts even in the warm-up, the rest does not
    sessions = [(sid, when, counted(laps)) for sid, when, laps in everything if counted(laps)] or everything
    last = sessions[-1][0]
    mine = for_car(RefKey.from_id(key_id), saved_setups())
    keep_files(db, key_id, mine)
    rows = {r["session_id"]: r for r in db.setups_used(key_id)}
    setups = {sid: CarSetup.from_json(r["data"]) for sid, r in rows.items()}
    bal = cfg["balance"]
    corners = db.corner_map(track_id(RefKey.from_id(key_id))) or []
    v = SetupView(keys, key_id, setups_dir() is not None, mine, last,
                  rows[last]["ref"] if last in rows else "", setups.get(last), trials(sessions, setups, cfg["setup"], corners, bal))
    v.small_effect = bal["small_effect"]
    v.best = best_lap(everything, setups, {sid: r["ref"] for sid, r in rows.items()}, cfg["setup"], corners, bal)
    if v.best and v.best.session_id in rows:
        v.best.raw = rows[v.best.session_id]["raw"]
    v.cfg, v.track = cfg["setup"], track.typical(sessions[-1][2])
    ref = RefKey.from_id(key_id)
    # the game leaves the class empty for some cars: the driver's setup files name it
    v.car_class = f"{db.session(last)['vehicle_class'] or (mine[0].setup.car if mine else '')} {ref.vehicle}"
    if ref.conditions != "bagnato":
        v.window = carcass_window(v.car_class, cfg["setup"])
    laps = track.alike(sessions[-1][2], v.track, v.cfg)
    v.laps_used = len(laps), len(sessions[-1][2])
    laps = counted(laps)
    model = B.fit(laps, bal) if len(laps) >= bal["min_laps"] else None
    if model is not None and corners:
        v.measured = True
        v.seen = B.findings(B.measure(laps, corners, model, bal), bal)
        since = v.best.since if v.best else None
        # with another steering lock the same steering means another angle
        if v.best and not v.best.is_last and not (since and any(d.field == "CONTROLS.SteerLock" for d in since.changes)):
            then = next(counted(laps) for sid, _, laps in everything if sid == v.best.session_id)
            v.seen = B.compare(v.seen, laps, track.alike(then, v.track, v.cfg), corners, bal)
    if not with_tyres:                                   # they need the whole recording
        return v
    try:
        with RecordingReader(Path(db.session(last)["recording_path"])) as events:
            v.tyres, v.facts = car_data(events, cfg["setup"])
        if v.facts:
            times = {t.meta["lap_number"]: t.lap_time for t in sessions[-1][2]}
            v.facts = replace(v.facts, own=own_window(times, v.facts.by_lap, cfg["setup"]))
        db.save_heat(last, v.facts.carcass if v.facts else ())
    except (OSError, RecordingError):
        pass                                             # the recording was moved or deleted
    left = [_OLD_READS]

    def stint_of(sid: int):
        stint = db.heat(sid)
        if stint is None and left[0] > 0:
            left[0] -= 1
            try:
                with RecordingReader(Path(db.session(sid)["recording_path"])) as events:
                    facts = car_data(events, cfg["setup"])[1]
                stint = facts.carcass if facts else ()
            except (OSError, RecordingError):
                stint = ()                               # gone for good: do not look for it at each visit
            db.save_heat(sid, stint)
        return stint or ()

    add_heat(v.trials, stint_of, cfg["setup"])
    return v


class SetupPage(QWidget):
    key_requested = Signal(str)
    setup_chosen = Signal(str, int, object)              # key, session, SavedSetup
    download_requested = Signal(str, bytes)              # file name, content
    folder_requested = Signal(object)                    # Path

    def __init__(self) -> None:
        from coach_lmu.ui.pages import table
        super().__init__()
        self.view = SetupView([])
        self.skipped: set[tuple[str, int]] = set()
        self.anyway = False                              # the driver wants a change the laps do not support
        self.offer: A.Change | None = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 22, 32, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(18)
        head.addWidget(label("Assetto", "h1"))
        self.key_box = QComboBox()
        self.key_box.currentIndexChanged.connect(lambda _i: self.key_requested.emit(self.key_box.currentData() or ""))
        head.addWidget(self.key_box)
        head.addStretch(1)
        lay.addLayout(head)
        self.empty = EmptyState("", [])
        lay.addWidget(self.empty, 1)
        # what to do on the left, what it is based on at its right
        self.top = QWidget()
        cols = QHBoxLayout(self.top)
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(14)
        self.left, right = QWidget(), QWidget()
        todo, based = QVBoxLayout(self.left), QVBoxLayout(right)
        for x in (todo, based):
            x.setContentsMargins(0, 0, 0, 0)
            x.setSpacing(14)
        cols.addWidget(self.left, 3)
        cols.addWidget(right, 2)
        lay.addWidget(self.top)

        self.file_card, fl = card()
        fl.addWidget(label("Assetto dell'ultima sessione", "h2"))
        self.file_box = QComboBox()
        self.file_box.activated.connect(self._chosen)
        fl.addWidget(self.file_box)
        fl.addWidget(label("LMU non dice quale assetto è caricato: se non è questo, scegli quello giusto. "
                           "Dopo ogni modifica salva l'assetto nel gioco, altrimenti l'app non la vede.", "muted", wrap=True))
        self.track_text = label("", wrap=True)
        fl.addWidget(self.track_text)
        self.uneven = label("", wrap=True)
        fl.addWidget(self.uneven)
        based.addWidget(self.file_card)

        self.best_card, bl = card()
        bl.addWidget(label("Assetto del tuo giro migliore", "h2"))
        self.best_title = label("", "mid", wrap=True)
        self.best_track = label("", "muted", wrap=True)
        self.best_text = label("", wrap=True)
        self.best_effect = label("", "muted", wrap=True)
        self.best_box = QComboBox()
        self.best_box.activated.connect(self._best_chosen)
        self.best_table = table(["Regolazione", "Giro migliore", "Ultima sessione"], (0,))
        self.best_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        for w in (self.best_title, self.best_track, self.best_text, self.best_effect, self.best_box, self.best_table):
            bl.addWidget(w)
        row = QHBoxLayout()
        self.all_btn = QPushButton()
        self.all_btn.clicked.connect(self._toggle_all)
        row.addWidget(self.all_btn)
        self.save_btn = QPushButton("Scarica questo assetto (.svm)")
        self.save_btn.clicked.connect(self._download)
        row.addWidget(self.save_btn)
        self.folder_btn = QPushButton("Apri la cartella degli assetti di LMU")
        self.folder_btn.clicked.connect(self._open_folder)
        row.addWidget(self.folder_btn)
        row.addStretch(1)
        bl.addLayout(row)
        self.said = label("", wrap=True)
        bl.addWidget(self.said)
        bl.addWidget(label("I valori restano salvati qui anche se poi modifichi o cancelli il file. L'app non scrive nel gioco: "
                           "per tornare a quell'assetto scarica il file e copialo tu nella cartella di LMU, oppure riporta i valori a mano.", "muted", wrap=True))
        self.show_all = False
        lay.addWidget(self.best_card)

        self.seen_card, sl = card()
        sl.addWidget(label("Cosa vedo nei tuoi giri", "h2"))
        self.seen_rows = QVBoxLayout()
        sl.addLayout(self.seen_rows)
        sl.addWidget(label("Il confronto è con la tua stessa auto quando curvi piano. Al limite ogni auto chiede più sterzo, quindi "
                           "la percentuale da sola non dice che sbagli.", "muted", wrap=True))
        based.addWidget(self.seen_card)
        based.addStretch(1)

        self.ask_card, al = card("panel", (24, 18, 24, 20))
        al.addWidget(label("Cosa senti tu?", "h2"))
        self.theme = ChipChoice([(k, text) for k, text, _ in A.THEMES], "balance", self._asked)
        self.symptoms = {k: ChipChoice(list(group), group[0][0], self._asked, columns=2) for k, _, group in A.THEMES}
        self.phase = ChipChoice(list(A.PHASES), "entry", self._asked)
        al.addWidget(self.theme)
        al.addSpacing(4)
        for w in self.symptoms.values():
            al.addWidget(w)
        al.addSpacing(4)
        al.addWidget(self.phase)
        self.judge = label("", wrap=True)
        self.title = label("", "mid", wrap=True)
        self.why = label("", wrap=True)
        al.addSpacing(4)
        al.addWidget(self.judge)
        al.addSpacing(4)
        al.addWidget(self.title)
        al.addWidget(self.why)
        self.risk = label("", wrap=True)
        self.source = label("", "muted", wrap=True)
        al.addWidget(self.risk)
        al.addWidget(self.source)
        self.note = label("Il valore è quello del tuo file. Cambia solo questo, salva "
                           "l'assetto e guida almeno 3 giri validi: decidono i tuoi tempi. Se nel gioco la regolazione è già al massimo, "
                           "passa alla prossima.", "muted", wrap=True)
        al.addWidget(self.note)
        row = QHBoxLayout()
        self.skip_btn = QPushButton("Proponi un'altra")
        self.skip_btn.clicked.connect(self._skip)
        row.addWidget(self.skip_btn)
        self.anyway_btn = QPushButton("Dammi comunque un consiglio")
        self.anyway_btn.clicked.connect(self._force)
        row.addWidget(self.anyway_btn)
        row.addStretch(1)
        al.addLayout(row)
        self.more_title = label("Se non basta, nell'ordine", "h2")
        self.more = QVBoxLayout()
        self.more.setSpacing(2)
        al.addSpacing(8)
        al.addWidget(self.more_title)
        al.addLayout(self.more)
        todo.addWidget(self.ask_card)

        self.trial_card, tl = card()
        tl.addWidget(label("Ha funzionato?", "h2"))
        self.trial_rows = QVBoxLayout()
        tl.addLayout(self.trial_rows)
        todo.addWidget(self.trial_card)
        todo.addStretch(1)

        self.tyre_card, yl = card()
        self.heat_title = label("Temperatura delle gomme, giro per giro", "h2")
        self.heat_text = label("", wrap=True)
        self.heat = table(["Giro dello stint", "Ant. sinistra", "Ant. destra", "Post. sinistra", "Post. destra"], (0,))
        self.heat.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.heat_note = label("", "muted", wrap=True)
        self.heat_btn = QPushButton("Lavora su questo")
        self.heat_btn.clicked.connect(self._work_on_heat)
        for w in (self.heat_title, self.heat_text):
            yl.addWidget(w)
        yl.addWidget(self.heat_btn, 0, Qt.AlignmentFlag.AlignLeft)
        for w in (self.heat, self.heat_note):
            yl.addWidget(w)
        yl.addSpacing(8)
        yl.addWidget(label("Gomme, medie dell'ultima sessione", "h2"))
        self.table = table(["Gomma", "Interno", "Centro", "Esterno", "Pressione", "Usura al giro"], (0,))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setMinimumHeight(190)
        yl.addWidget(self.table)
        yl.addWidget(label("Interno, centro ed esterno sono la superficie, che cambia in pochi metri. Per capire se la gomma è pronta guarda la carcassa.",
                           "muted", wrap=True))
        lay.addWidget(self.tyre_card)
        lay.addStretch(1)
        self.show_view(self.view)

    # -- content -----------------------------------------------------------------
    def show_view(self, v: SetupView) -> None:
        if v.key_id != self.view.key_id:
            self.skipped.clear()
            self.show_all = False
        self.view = v
        self.key_box.blockSignals(True)
        self.key_box.clear()
        for k in v.keys:
            self.key_box.addItem(RefKey.from_id(k).as_text(), k)
        self.key_box.setCurrentIndex(max(0, self.key_box.findData(v.key_id)))
        self.key_box.blockSignals(False)
        if not v.keys:
            self.empty.say("Qui trovi cosa cambiare sull'auto", ["Guida con il coach acceso e fai almeno un giro valido.",
                                                                 "Salva nel gioco l'assetto che stai usando.",
                                                                 "Torna qui e dimmi cosa senti: ti propongo una sola modifica."])
        elif not v.folder_found:
            self.empty.say("Non trovo gli assetti di LMU", ["Non vedo la cartella degli assetti del gioco su questo PC.",
                                                            "Avvia LMU e salva un assetto per quest'auto.", "Poi riapri questa pagina."])
        elif not v.files:
            self.empty.say("Nessun assetto salvato per quest'auto", ["Salva nel gioco l'assetto che stai usando.", "Poi riapri questa pagina."])
        for w, on in ((self.key_box, v.keys), (self.empty, not v.files), (self.top, v.files or v.measured), (self.left, v.used or v.trials),
                      (self.file_card, v.files),
                      (self.ask_card, v.used), (self.trial_card, v.trials), (self.tyre_card, v.tyres),
                      (self.seen_card, v.measured), (self.best_card, v.best and (v.best.setup or v.files))):
            w.setVisible(bool(on))
        self._files()
        self._best()
        self._trials()
        self._tyres()
        self._seen()
        self._offer()

    def _files(self) -> None:
        v = self.view
        self.file_box.clear()
        for i, f in enumerate(v.files):
            self.file_box.addItem(f"{f.name}  ·  {f.folder}", i)
        at = next((i for i, f in enumerate(v.files) if f.ref == v.used_ref), -1)
        self.file_box.setPlaceholderText(v.used_ref or "Scegli il tuo assetto")
        self.file_box.setCurrentIndex(at)
        used, total = v.laps_used
        self.track_text.setText(f"Pista nell'ultima sessione: {A.track_text(v.track)}. I consigli valgono per queste condizioni." + (
            f" Durante la sessione è cambiata: uso solo {used} giri su {total}." if used < total else ""))
        odd = uneven(v.used) if v.used else []
        self.uneven.setVisible(bool(odd))
        self.uneven.setText("Sinistra e destra diverse, controlla che sia voluto:\n" + "\n".join(odd))

    def _chosen(self, i: int) -> None:
        if 0 <= i < len(self.view.files):
            self.setup_chosen.emit(self.view.key_id, self.view.session_id, self.view.files[i])

    def _best(self) -> None:
        from coach_lmu.ui.charts import fmt_lap
        from coach_lmu.ui.pages import item, local_time
        v, b = self.view, self.view.best
        if b is None:
            return
        fuel = "" if b.fuel is None else f" · benzina {100 * b.fuel:.0f}%"
        self.best_title.setText(f"{fmt_lap(b.lap_time)} · {local_time(b.when)}{fuel}" + (f" · {b.ref.split('/')[-1]}" if b.ref else ""))
        self.best_track.setText(f"Pista in quel giro: {A.track_text(b.track)}.")
        self.best_text.setText(A.best_text(b, v.cfg))
        self.best_effect.setText(A.effect_text(b.since.effect, v.small_effect) if b.since and b.since.changes else "")
        self.best_effect.setVisible(bool(self.best_effect.text()))
        # the card above already corrects the latest session
        self.best_box.setVisible(not b.is_last and bool(v.files))
        self.best_box.clear()
        for f in v.files:
            self.best_box.addItem(f"{f.name}  ·  {f.folder}" + ("  ·  salvato dopo quel giro" if b.saved_later(f) else ""))
        self.best_box.setPlaceholderText(b.ref or "Scegli l'assetto di quel giro")
        self.best_box.setCurrentIndex(next((i for i, f in enumerate(v.files) if f.ref == b.ref), -1))

        now = None if b.is_last else v.used
        changed = {d.field for d in b.since.changes} if b.since else set()
        fields = [f for f in NAMES if b.setup and f in b.setup.values and (self.show_all or f in changed)]
        self.best_table.setVisible(bool(fields))
        self.best_table.setColumnHidden(2, now is None)
        self.best_table.setRowCount(len(fields))
        for r, f in enumerate(fields):
            cells = (NAMES[f], b.setup.values[f].label, now.values[f].label if now and f in now.values else "–")
            for i, text in enumerate(cells):
                self.best_table.setItem(r, i, item(text, i > 0))
        self.best_table.setFixedHeight(min(len(fields), 12) * self.best_table.verticalHeader().defaultSectionSize() + 40)
        self.all_btn.setVisible(b.setup is not None)
        self.save_btn.setVisible(b.setup is not None)
        self.save_btn.setEnabled(bool(b.raw))
        self.folder_btn.setVisible(bool(b.raw) and v.folder_found)
        self.say("" if b.raw or b.setup is None else "Di quell'assetto ho i valori ma non il file: è cambiato dopo quella "
                                                    "sessione, prima che l'app ne conservasse una copia.")
        self.all_btn.setText(("Mostra solo le differenze" if changed else "Nascondi i valori") if self.show_all else "Mostra tutti i valori")

    def say(self, text: str) -> None:
        self.said.setText(text)
        self.said.setVisible(bool(text))

    def _download(self) -> None:
        from coach_lmu.ui.charts import fmt_lap
        b = self.view.best
        if b and b.raw:
            name = f"{b.ref.split('/')[-1]} {fmt_lap(b.lap_time).replace(':', '.')}"
            self.download_requested.emit("".join("_" if c in '<>:"/\\|?*' else c for c in name), b.raw)

    def _open_folder(self) -> None:
        root = setups_dir()
        if root and self.view.best:
            track_folder = root / self.view.best.ref.split("/")[0]
            self.folder_requested.emit(track_folder if track_folder.is_dir() else root)

    def _toggle_all(self) -> None:
        self.show_all = not self.show_all
        self._best()

    def _best_chosen(self, i: int) -> None:
        if self.view.best and 0 <= i < len(self.view.files):
            self.setup_chosen.emit(self.view.key_id, self.view.best.session_id, self.view.files[i])

    def _trials(self) -> None:
        clear(self.trial_rows)
        for n, tr in enumerate(reversed(self.view.trials)):
            self.trial_rows.addWidget(label(A.changes_text(tr.changes), "" if n == 0 else "muted", wrap=True))
            text = A.verdict_text(tr.verdict, self.view.cfg)
            if len(tr.changes) > 1 and tr.verdict.kind in ("better", "worse"):
                text += " Hai cambiato più cose insieme: il risultato vale per tutte, non per una sola."
            self.trial_rows.addWidget(label(text, "h2" if n == 0 else "muted", wrap=True))
            if tr.effect:
                self.trial_rows.addWidget(label(A.effect_text(tr.effect, self.view.small_effect), "" if n == 0 else "muted", wrap=True))
            if tr.heat:
                self.trial_rows.addWidget(label(A.heat_text(tr.heat, self.view.cfg["heat_noise_c"]), "" if n == 0 else "muted", wrap=True))
            self.trial_rows.addSpacing(8)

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

        self._heat()

    def _heat(self) -> None:
        """The carcass on each lap of the longest stint, against the window of the class."""
        from coach_lmu.ui import theme
        from coach_lmu.ui.pages import item
        v = self.view
        stint = v.facts.carcass if v.facts else ()
        for w in (self.heat_title, self.heat_text, self.heat, self.heat_note):
            w.setVisible(bool(stint))
        bal = v.facts.balance if v.facts else None
        self.heat_btn.setVisible(bool(bal and v.used and abs(bal.front - bal.rear) >= v.cfg["heat_axle_c"]))
        if not stint:
            return
        best, band = v.facts.optimal, v.cfg["optimal_band_c"]
        said = [A.optimal_text("", stint, best, band) if best else A.carcass_text("", stint, v.window), A.balance_text(bal, v.cfg["heat_axle_c"]) if bal else "",
                A.own_text(v.facts.own) if v.facts.own else ""]
        self.heat_text.setText("\n".join(x for x in said if x))
        self.heat_note.setText("È la carcassa, l'interno della gomma. Il giro 1 è quello di uscita." + (
            f" Verde: entro {band:.0f} °C dall'ottimale di LMU. Blu ↓: più fredda. Rosso ↑: più calda. I {band:.0f} °C sono un margine scelto dall'app, e LMU "
            "non dice se l'ottimale vale per la carcassa o per la superficie." if best else
            " Blu ↓: sotto la finestra. Verde: dentro. Rosso ↑: sopra. La finestra è indicativa: LMU non ha pubblicato l'ottimale." if v.window else ""))
        most = v.cfg["carcass_rows"]
        rows = range(len(stint)) if len(stint) <= most else sorted({round(i * (len(stint) - 1) / (most - 1)) for i in range(most)})
        self.heat.setRowCount(len(rows))
        for r, n in enumerate(rows):
            self.heat.setItem(r, 0, item(str(n + 1), False))
            for c, t in enumerate(stint[n], 1):
                lo, hi = (best[c - 1] - band, best[c - 1] + band) if best else v.window or (t, t)
                side = -1 if round(t) < round(lo) else 1 if round(t) > round(hi) else 0
                cell = item(f"{t:.0f} °C" + {-1: " ↓", 1: " ↑"}.get(side, ""), True)
                if best or v.window:
                    cell.setForeground({-1: theme.REF, 0: theme.GAIN, 1: theme.LOSS}[side])
                self.heat.setItem(r, c, cell)
        self.heat.setFixedHeight(self.heat.horizontalHeader().sizeHint().height() + 36 * len(rows) + 4)

    def _seen(self) -> None:
        clear(self.seen_rows)
        for f in self.view.seen:
            row = QVBoxLayout()
            row.setSpacing(6)
            text = QVBoxLayout()
            text.addWidget(label(A.finding_title(f), "h2" if f.general else "", wrap=True))
            text.addWidget(label(f"{A.finding_text(f, self.view.small_effect)} {A.finding_meaning(f)}", "" if f.general else "muted",
                                 wrap=True))
            row.addLayout(text)
            if f.general:
                b = QPushButton("Lavora su questo" if f.worse else "Lo sento anch'io")
                b.clicked.connect(lambda _=False, f=f: self._work_on(f))
                row.addWidget(b, 0, Qt.AlignmentFlag.AlignLeft)
            self.seen_rows.addLayout(row)
        if not self.view.seen:
            self.seen_rows.addWidget(label("Nessun problema che si ripete: l'assetto non è la prima cosa da toccare.", wrap=True))

    def _work_on_heat(self) -> None:
        b = self.view.facts.balance
        self.theme.buttons["tyres"].click()
        self.symptoms["tyres"].buttons["front_hotter" if b.front > b.rear else "rear_hotter"].click()

    def _work_on(self, f: B.Finding) -> None:
        self.theme.buttons["balance"].click()
        self.symptoms["balance"].buttons[f.behaviour].click()
        self.phase.buttons[f.phase].click()

    def _force(self) -> None:
        self.anyway = True
        self._offer()

    def symptom(self) -> str:
        return self.symptoms[self.theme.value()].value()

    def _offer(self) -> None:
        b, ph, theme = self.symptom(), self.phase.value(), self.theme.value()
        for k, w in self.symptoms.items():
            w.setVisible(k == theme)
        self.phase.setVisible(A.needs_phase(b))
        v = self.view
        self.offer = None
        others: list[A.Change] = []
        said, sensible = A.judgement(b, ph, v.measured, v.seen, v.facts, v.cfg.get("small_wear", 0.0), v.window, v.cfg.get("heat_axle_c", 8.0),
                                     v.cfg.get("optimal_band_c", 10.0))
        waiting = bool(v.trials) and v.trials[-1].verdict.kind == "waiting"
        go = waiting or sensible or self.anyway
        self.judge.setText(said)
        for w in (self.title, self.why, self.note, self.skip_btn):
            w.setVisible(go)
        self.anyway_btn.setVisible(not go)
        if waiting:
            self.title.setText("Prima finisci la prova in corso")
            self.why.setText(A.verdict_text(v.trials[-1].verdict))
        elif v.used is not None and go:
            failed = {(t.changes[0].field, t.changes[0].step) for t in v.trials
                      if len(t.changes) == 1 and t.verdict.kind in ("worse", "unclear")}
            labels = {(f, x.index): x.label for s in v.files if s.setup.car == v.used.car
                      for f, x in s.setup.values.items() if x.index == x.right}
            self.offer, *others = A.suggestions(v.used, b, ph, failed | self.skipped, labels, v.seen) or [None]
            if self.offer is None:
                self.title.setText("Non ho altre modifiche da proporre per questo problema")
                self.why.setText("Quelle che la tua auto permette le hai già provate o scartate, oppure peggiorerebbero un altro "
                                 "problema che vedo nei tuoi giri. Può dipendere dalla guida: guarda Analisi.")
            else:
                self.title.setText(self.offer.text)
                felt = next((A.heat_text(t.heat, v.cfg["heat_noise_c"]) for t in reversed(v.trials)
                             if t.heat and [(c.field, c.step) for c in t.changes] == [self.offer.id]), "")
                self.why.setText(" ".join(x for x in (self.offer.why, self.offer.caution,
                                                      felt and f"L'ultima volta che l'hai provata: {felt}") if x))
                self.risk.setText(f"Può peggiorare: {self.offer.risk}.")
                self.source.setText(A.source_text(self.offer.source, v.car_class))
        for w in (self.risk, self.source):
            w.setVisible(self.offer is not None)
        clear(self.more)
        for n, c in enumerate(others[:2], 2):
            self.more.addWidget(label(f"{n}. {c.text}", wrap=True))
            self.more.addWidget(label(f"{c.why} Può peggiorare: {c.risk}.", "muted", wrap=True))
        self.more_title.setVisible(bool(others))
        self.skip_btn.setEnabled(self.offer is not None)

    def _asked(self, _key: str) -> None:
        self.skipped.clear()
        self.anyway = False
        self._offer()

    def _skip(self) -> None:
        if self.offer is not None:
            self.skipped.add(self.offer.id)
            self._offer()
