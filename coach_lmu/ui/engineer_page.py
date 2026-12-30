"""The engineer's page: verdict and topics, next run, diary (ADR-0022)."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QPainter
from PySide6.QtWidgets import QAbstractItemView, QComboBox, QGridLayout, QHBoxLayout, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from coach_lmu.coaching import engineer_it as T
from coach_lmu.coaching.setup_advice import track_text
from coach_lmu.core.reference import RefKey
from coach_lmu.engineer import SETUP, EngineerView
from coach_lmu.ui.charts import fmt_lap
from coach_lmu.ui.theme import DIM, GAIN, LOSS
from coach_lmu.ui.widgets import ChipChoice, card, clear, label


class LapLossBars(QWidget):
    """Seconds lost in a corner, one bar per lap; laps with a big mistake are hatched."""

    def __init__(self, series) -> None:
        super().__init__()
        self.series = series
        self.setFixedHeight(84)
        self.setAccessibleName("Tempo perso giro per giro")

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        counted = [abs(v) for v, ok in self.series if ok]
        scale = max(counted, default=0.0) or 1.0
        w, h = min(34.0, self.width() / max(1, len(self.series))), self.height() - 4.0
        for i, (v, ok) in enumerate(self.series):
            tall = h if not ok else max(3.0, h * abs(v) / scale)
            p.setBrush(QBrush(DIM, Qt.BrushStyle.BDiagPattern) if not ok else LOSS if v > 0 else GAIN)
            p.drawRect(QRectF(i * w, self.height() - tall, w - 5, tall))
        p.end()


def _lines(rows, strong: int = -1) -> QGridLayout:
    g = QGridLayout()
    g.setHorizontalSpacing(16)
    g.setVerticalSpacing(8)
    g.setColumnMinimumWidth(0, 160)
    g.setColumnStretch(1, 1)
    for i, (name, text) in enumerate(rows):
        g.addWidget(label(name, "muted"), i, 0, Qt.AlignmentFlag.AlignTop)
        g.addWidget(label(text, "accent" if i == strong else "", wrap=True), i, 1)
    return g


class EngineerPage(QWidget):
    key_requested = Signal(str)
    trial_requested = Signal(object)                     # Topic | Change
    trial_stopped = Signal(int)

    def __init__(self) -> None:
        from coach_lmu.ui.pages import table
        super().__init__()
        self.view = EngineerView([])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(14)
        lay.addWidget(label("Ingegnere", "h1"))
        self.key_box = QComboBox()
        self.key_box.currentIndexChanged.connect(lambda _i: self.key_requested.emit(self.key_box.currentData() or ""))
        lay.addWidget(self.key_box)
        self.tabs = ChipChoice([("debrief", "Debrief"), ("plan", "Prossima uscita"), ("diary", "Diario")], "debrief", self._tab)
        lay.addWidget(self.tabs)
        self.empty = label("Guida qualche giro valido con il coach acceso: poi qui trovi cosa ne pensa l'ingegnere.", wrap=True)
        lay.addWidget(self.empty)
        self.stack = QStackedWidget()
        self.debrief_box, self.plan_box = QVBoxLayout(), QVBoxLayout()
        for box in (self.debrief_box, self.plan_box):
            page = QWidget()
            page.setLayout(box)
            box.setContentsMargins(0, 0, 0, 0)
            box.setSpacing(14)
            self.stack.addWidget(page)
        dc, dl = card()
        self.diary_note = label("", "muted", wrap=True)
        dl.addWidget(self.diary_note)
        self.diary = table(["Prova", "Perché", "Previsione", "Risultato", "Decisione"], (0, 1, 2, 3, 4))
        self.diary.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.diary.setWordWrap(True)
        dl.addWidget(self.diary)
        self.stack.addWidget(dc)
        lay.addWidget(self.stack)
        lay.addStretch(1)
        self.start_btn: QPushButton | None = None
        self.stop_btn: QPushButton | None = None
        self.show_view(self.view)

    def _tab(self, name: str) -> None:
        self.stack.setCurrentIndex(("debrief", "plan", "diary").index(name))
        for i in range(self.stack.count()):              # only the page shown decides the height
            p = self.stack.widget(i).sizePolicy()
            mode = p.Policy.Preferred if i == self.stack.currentIndex() else p.Policy.Ignored
            self.stack.widget(i).setSizePolicy(mode, mode)
        self.stack.adjustSize()

    def show_view(self, v: EngineerView) -> None:
        self.view = v
        self.key_box.blockSignals(True)
        self.key_box.clear()
        for k in v.keys:
            self.key_box.addItem(RefKey.from_id(k).as_text(), k)
        self.key_box.setCurrentIndex(v.keys.index(v.key_id) if v.key_id in v.keys else -1)
        self.key_box.blockSignals(False)
        there = v.report is not None
        self.empty.setVisible(not there)
        for w in (self.key_box, self.tabs, self.stack):
            w.setVisible(there)
        clear(self.debrief_box)
        clear(self.plan_box)
        self.start_btn = self.stop_btn = None
        if there:
            self._fill_debrief(v)
            self._fill_plan(v)
            self._fill_diary(v)
            self._tab(self.tabs.value())

    # -- debrief ---------------------------------------------------------------
    def _fill_debrief(self, v: EngineerView) -> None:
        d = v.report
        c, l = card("hero", spacing=10)
        l.addWidget(label(T.verdict_text(d), "h2", wrap=True))
        facts = [f"Giro migliore {fmt_lap(d.best)}", f"giro tipico {fmt_lap(d.typical)}", f"{d.laps} giri validi con pista simile", track_text(d.track),
                 "benzina non registrata" if d.fuel is None else f"benzina alla partenza {100 * d.fuel:.0f}%"]
        l.addWidget(label(" · ".join(facts), "muted", wrap=True))
        self.debrief_box.addWidget(c)
        if v.just_closed is not None:
            r = v.just_closed
            c, l = card()
            l.addWidget(label("PROVA FINITA", "kicker"))
            l.addWidget(label(r["title"], "h2", wrap=True))
            l.addWidget(label(r["result"], wrap=True))
            l.addWidget(label(r["decision"], "gain" if r["status"] == "confirmed" else "loss" if r["status"] == "refuted" else "accent", wrap=True))
            self.debrief_box.addWidget(c)
        if v.trial is not None:
            r = v.trial
            c, l = card("advice", (18, 14, 18, 16))
            l.addWidget(label("PROVA IN CORSO", "kicker"))
            l.addWidget(label(r["title"], "h2", wrap=True))
            l.addLayout(_lines([("Cosa fare", r["action"]), ("Come va", T.outcome_text(r, v.outcome, self._setup_cfg())),
                                ("Come lo verifichiamo", r["prediction"])], 0))
            self.stop_btn = QPushButton("Interrompi la prova")
            self.stop_btn.clicked.connect(lambda _=False, i=r["id"]: self.trial_stopped.emit(i))
            self._button(l, self.stop_btn)
            self.debrief_box.addWidget(c)
        first = v.trial is None
        for t in d.topics:
            if v.trial is not None and (t.corner, t.kind) == (v.trial["corner"], v.trial["kind"]):
                continue
            self._topic(t, first)
            first = False
        self._setup_card(v)
        c, l = card()
        l.addWidget(label("GIRI CON ERRORI", "kicker"))
        l.addWidget(label(T.bad_laps_text(d) if d.enough else "Li guardo quando ci sono abbastanza giri.", wrap=True))
        if d.unclear:
            l.addSpacing(6)
            l.addWidget(label("QUELLO CHE NON TI FACCIO CORREGGERE", "kicker"))
            l.addWidget(label(T.unclear_text(d), wrap=True))
        self.debrief_box.addWidget(c)

    @staticmethod
    def _button(lay, b: QPushButton) -> None:
        row = QHBoxLayout()
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

    def _setup_cfg(self) -> dict:
        from coach_lmu.config import load_config
        from coach_lmu.storage import paths
        return load_config(paths.user_config_path())["setup"]

    def _topic(self, t, active: bool) -> None:
        title, lines = T.topic_text(t, self.view.rival)
        c, l = card(spacing=10)
        l.addWidget(label("LAVORA SU QUESTA" if active else "DOPO", "accent" if active else "kicker"))
        row = QHBoxLayout()
        row.addWidget(label(title, "h2", wrap=True), 1)
        row.addWidget(label(f"{T.sec(t.loss_s)} a giro", "loss"))
        l.addLayout(row)
        l.addLayout(_lines(list(zip(T.LINES, lines)), 2))
        l.addWidget(label(T.reliability_text(t), "muted", wrap=True))
        data = QWidget()
        dl = QVBoxLayout(data)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.addWidget(LapLossBars(t.series))
        dl.addWidget(label("Tempo perso, un giro per barra. Verde: guadagni. Tratteggiato: giro con un errore, non contato.", "muted", wrap=True))
        dl.addWidget(label(T.data_text(t), "muted", wrap=True))
        data.hide()
        row = QHBoxLayout()
        if active:
            self.start_btn = QPushButton("Provo questa")
            self.start_btn.setObjectName("primary")
            self.start_btn.clicked.connect(lambda _=False, x=t: self.trial_requested.emit(x))
            row.addWidget(self.start_btn)
        more = QPushButton("Mostra i dati")

        def toggle() -> None:
            data.setVisible(data.isHidden())
            more.setText("Mostra i dati" if data.isHidden() else "Nascondi i dati")

        more.clicked.connect(lambda _=False: toggle())
        row.addWidget(more)
        row.addStretch(1)
        l.addLayout(row)
        l.addWidget(data)
        self.debrief_box.addWidget(c)

    def _setup_card(self, v: EngineerView) -> None:
        c, l = card(spacing=10)
        l.addWidget(label("ASSETTO", "kicker"))
        if v.change is not None and not (v.trial is not None and v.trial["kind"] == SETUP):
            free = v.trial is None and not v.report.topics
            l.addWidget(label("L'auto è cambiata in peggio" if free else "L'auto è cambiata in peggio, ma prima finiamo con la guida", "h2", wrap=True))
            l.addLayout(_lines(list(zip(T.LINES, T.change_text(v.finding, v.change))), 2))
            if free:
                l.addWidget(label("Provala solo se lo senti anche tu guidando. Se senti altro, dillo nella pagina «Assetto».", "muted", wrap=True))
                self.start_btn = QPushButton("Lo sento anch'io: provo questa")
                self.start_btn.setObjectName("primary")
                self.start_btn.clicked.connect(lambda _=False: self.trial_requested.emit(v.change))
                self._button(l, self.start_btn)
        else:
            if not v.report.enough:
                text = "Non toccarlo: con così pochi giri ogni confronto sarebbe un caso."
            elif v.trial is not None and v.trial["kind"] == SETUP:
                text = "Tieni solo la modifica della prova."
            elif v.finding is not None:
                text = "L'auto è peggiorata, ma non ho una modifica di cui sono sicuro per questo assetto. Non ti faccio provare a caso."
            elif v.measured:
                text = "Non toccarlo: nei tuoi giri non vedo un peggioramento dell'auto."
            else:
                text = "Non toccarlo: in questi giri non riesco a misurare come si comporta l'auto."
            l.addWidget(label(text, wrap=True))
        self.debrief_box.addWidget(c)

    # -- next run and diary ------------------------------------------------------
    def _fill_plan(self, v: EngineerView) -> None:
        action = prediction = ""
        setup_trial = v.trial is not None and v.trial["kind"] == SETUP
        if v.trial is not None:
            action, prediction = v.trial["action"], v.trial["prediction"]
        elif v.report.topics:
            _, lines = T.topic_text(v.report.topics[0], v.rival)
            action, prediction = lines[2], lines[4]
        c, l = card(spacing=10)
        l.addWidget(label("PROSSIMA USCITA", "kicker"))
        l.addLayout(_lines(T.plan(v.report, action, prediction, v.setup_ref, setup_trial), 0))
        if v.trial is None and v.report.topics:
            l.addWidget(label("Per farmi controllare il risultato, premi «Provo questa» nel debrief prima di guidare.", "muted", wrap=True))
        self.plan_box.addWidget(c)
        self.plan_box.addStretch(1)

    def _fill_diary(self, v: EngineerView) -> None:
        from coach_lmu.ui.pages import item
        self.diary_note.setText("Ogni prova con la sua previsione, la più recente in alto." if v.diary
                                else "Ancora vuoto. Si riempie quando premi «Provo questa» nel debrief.")
        self.diary.setVisible(bool(v.diary))
        self.diary.setRowCount(len(v.diary))
        for i, r in enumerate(v.diary):
            state = r["decision"] or ("In corso" if r["status"] == "open" else "")
            for j, text in enumerate((r["title"], r["reason"], r["prediction"], r["result"], state)):
                self.diary.setItem(i, j, item(text))
        self.diary.resizeRowsToContents()
        self.diary.setMinimumHeight(self.diary.horizontalHeader().height() + sum(self.diary.rowHeight(i) for i in range(len(v.diary))) + 6)
