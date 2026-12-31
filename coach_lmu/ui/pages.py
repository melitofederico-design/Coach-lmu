"""The pages of the main window. They only show data and emit signals; ``main_window`` does the work."""

from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog,
                               QLabel, QPushButton, QScrollArea, QSlider, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from coach_lmu import __version__
from coach_lmu.coaching import messages_it as M
from coach_lmu.coaching.session_plan import Coaching
from coach_lmu.core.analysis import KeyAnalysis
from coach_lmu.core.progress import Progress
from coach_lmu.storage import paths
from coach_lmu.ui.charts import (BrakeRuler, Charts, Compared, CornerRow, EmptyCard, EmptyState, HeroMap, LapBars, LineView,
                                 TrackMap, TrendChart, fmt_lap, signed)
from coach_lmu.ui.live_panel import LivePanel
from coach_lmu.ui.overlay import ELEMENTS, FULLSCREEN_NOTE, PROFILES, OverlaySettings
from coach_lmu.ui.theme import GAIN, LOSS
from coach_lmu.ui.widgets import ChipChoice, ManyChoice, card, chip, clear, label, restyle


def key_text(ka: KeyAnalysis) -> str:
    k = ka.key
    return " · ".join(x for x in (k.vehicle, k.conditions, f"gomme {k.compound}" if k.compound else "",
                                  f"{k.track_length_m / 1000:.3f} km".replace(".", ",")) if x)


def local_time(utc_text: str) -> str:
    """SQLite stores UTC; the driver wants the time on the wall."""
    try:
        return datetime.fromisoformat(utc_text).replace(tzinfo=timezone.utc).astimezone().strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return utc_text


def without_name(text: str, name: str) -> str:
    """The advice under a title that already names the corner."""
    text = text.removeprefix(f"{name}: ")
    return text[:1].upper() + text[1:]


def scrolled(page: QWidget) -> QScrollArea:
    page.setObjectName("page")
    s = QScrollArea()
    s.setWidgetResizable(True)
    s.setWidget(page)
    return s


def item(text: str, right: bool = False, data=None) -> QTableWidgetItem:
    it = QTableWidgetItem(text)
    it.setTextAlignment((Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
                        | Qt.AlignmentFlag.AlignVCenter)
    if data is not None:
        it.setData(Qt.ItemDataRole.UserRole, data)
    return it


def table(columns: list[str], stretch: tuple[int, ...]) -> QTableWidget:
    t = QTableWidget(0, len(columns))
    t.setHorizontalHeaderLabels(columns)
    t.verticalHeader().setVisible(False)
    t.verticalHeader().setDefaultSectionSize(36)
    t.setShowGrid(False)
    t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    t.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    hh = t.horizontalHeader()
    hh.setHighlightSections(False)
    hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    hh.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    for c in stretch:
        hh.setSectionResizeMode(c, QHeaderView.ResizeMode.Stretch)
    return t


# --------------------------------------------------------------------------- home


class HomePage(QWidget):
    """The track with the corners to work on; the commands stay in the bar below, whatever is scrolled."""

    lost_accepted = Signal()
    lost_ignored = Signal()
    start_requested = Signal()
    diagnose_requested = Signal()
    corner_opened = Signal(int)
    settings_changed = Signal()
    reference_changed = Signal()

    STEPS = ["Avvia LMU ed entra in pista con la tua auto.",
             "Esci dai box e fai 4 giri di riscaldamento.",
             "Il primo giro valido diventa il tuo riferimento: qui vedrai la pista con le curve dove perdi tempo."]

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        self._blocks: list[tuple[QWidget, QHBoxLayout, int]] = []
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        content = QWidget()
        self.scroll = scrolled(content)
        outer.addWidget(self.scroll, 1)
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 0, 24)
        lay.setSpacing(18)

        self.live = LivePanel(settings)
        self.live.hide()
        self._add(lay, self.live, top=24)

        self.lost_card, bl = card()
        br = QHBoxLayout()
        self.lost_note = label("", wrap=True)
        br.addWidget(self.lost_note, 1)
        self.lost_add = QPushButton("Aggiungi alle sessioni")
        self.lost_add.clicked.connect(self.lost_accepted.emit)
        self.lost_skip = QPushButton("Non chiedermelo più")
        self.lost_skip.clicked.connect(self.lost_ignored.emit)
        for b in (self.lost_add, self.lost_skip):
            br.addWidget(b)
        bl.addLayout(br)
        self.lost_card.hide()
        self._add(lay, self.lost_card, top=18)

        self.top_box = QWidget()
        tb = QVBoxLayout(self.top_box)
        tb.setContentsMargins(0, 0, 0, 0)
        self.map = HeroMap()
        self.map.corner_clicked.connect(self.corner_opened.emit)
        tb.addWidget(self.map)
        self._labels_on_map()
        lay.addWidget(self.top_box)

        self.plan_card, pl = card("page", (32, 0, 32, 0), 10)
        head = QHBoxLayout()
        head.addWidget(label("Piano per la prossima sessione", "h2"))
        head.addStretch(1)
        head.addWidget(label("Su cosa lavori oggi", "muted"))
        self.focus = ManyChoice(list(M.FOCUS_LABELS.items()), settings.focus, self._focus)
        head.addWidget(self.focus)
        pl.addLayout(head)
        self.plan_note = label("Dopo almeno 3 giri validi trovi qui le 3 curve dove perdi più tempo, con un "
                               "esercizio ciascuna.", "muted", wrap=True)
        pl.addWidget(self.plan_note)
        self.improved = label("", "gain", wrap=True)
        self.improved.hide()
        pl.addWidget(self.improved)
        self.plan_row = QHBoxLayout()
        self.plan_row.setSpacing(14)
        pl.addLayout(self.plan_row)
        lay.addWidget(self.plan_card)

        self.laps_card, ll = card("page", (32, 6, 32, 0))
        head = QHBoxLayout()
        head.addWidget(label("Ultima sessione", "h2"))
        head.addStretch(1)
        self.laps_note = label("", "muted")
        head.addWidget(self.laps_note)
        ll.addLayout(head)
        self.bars = LapBars()
        ll.addWidget(self.bars)
        self.laps_card.hide()
        lay.addWidget(self.laps_card)
        lay.addStretch(1)
        outer.addWidget(self._bar())
        self.sync()

    def _add(self, lay: QVBoxLayout, w: QWidget, top: int) -> None:
        """A block with the page margins, which must leave no gap when it is hidden (see ``_place``)."""
        box = QHBoxLayout()
        box.addWidget(w)
        lay.addLayout(box)
        self._blocks.append((w, box, top))

    def _labels_on_map(self) -> None:
        self.title = label("Benvenuto", "title", wrap=True)
        self.subtitle = label("Coach LMU impara dai tuoi giri migliori e ti dice curva per curva dove perdi tempo.", "muted", wrap=True)
        self.ref_title = label("Il tuo riferimento", "muted")
        self.ref_time = label("–", "huge")
        self.ref_note = label("ancora nessun giro valido", "muted", wrap=True)
        self.margin = label("–", "gain")
        self.margin_note = label("già dimostrato da te", "")
        self.ideal_time = label("", "muted")
        self.names = QWidget(self.map)
        nl = QVBoxLayout(self.names)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(2)
        nl.addWidget(self.title)
        nl.addWidget(self.subtitle)
        nl.addStretch(1)
        self.times = QWidget(self.map)
        self.times.setObjectName("clear")
        rl = QVBoxLayout(self.times)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        for w in (self.ref_title, self.ref_time, self.ref_note):
            w.setAlignment(Qt.AlignmentFlag.AlignRight)
            rl.addWidget(w)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addStretch(1)
        for w in (self.margin, self.margin_note):
            row.addWidget(w)
        self.margin_row = QWidget()
        self.margin_row.setLayout(row)
        row.setContentsMargins(0, 6, 0, 0)
        rl.addWidget(self.margin_row)
        self.ideal_time.setAlignment(Qt.AlignmentFlag.AlignRight)
        rl.addWidget(self.ideal_time)
        self.caption = label("", "muted")
        self.caption.setParent(self.map)
        self.steps = EmptyCard("Per cominciare", self.STEPS)
        self.steps.setParent(self.map)
        self.times.hide()
        self.map.keep_clear = [self.names, self.times, self.caption]

    def _bar(self) -> QWidget:
        self.bar, bl = card("bar", (32, 14, 32, 14))
        row = QHBoxLayout()
        row.setSpacing(20)
        self.start_btn = QPushButton("▶  Avvia il coach")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start_requested.emit)
        row.addWidget(self.start_btn)
        self.auto = chip("Avvio automatico", self.settings.auto_start)
        self.auto.setToolTip("Parte quando esci dai box e si ferma quando torni: Coach LMU deve restare aperto.")
        self.auto.clicked.connect(self._auto)
        self.reference = ChipChoice([("fastest", "Il più veloce"), ("self", "Me stesso")],
                                    self.settings.reference, self._reference)
        self.mode = ChipChoice([("hud", "HUD e audio"), ("audio", "Solo audio")], "hud", self._mode)
        self.diag_btn = QPushButton("Verifica")
        self.diag_btn.setToolTip("Controlla per 15 secondi se Coach LMU riceve i dati dal gioco.")
        self.diag_btn.clicked.connect(self.diagnose_requested.emit)
        for text, w in (("Quando esci dai box", self.auto), ("Chi vuoi seguire, con la tua auto", self.reference), ("In gioco", self.mode),
                        ("LMU non risponde?", self.diag_btn)):
            col = QVBoxLayout()
            col.setSpacing(4)
            col.addWidget(label(text, "kicker"))
            col.addWidget(w)
            row.addLayout(col)
            if w in (self.auto, self.mode):
                row.addStretch(1)
        bl.addLayout(row)
        return self.bar

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._place()

    def showEvent(self, e) -> None:
        super().showEvent(e)
        self._place()

    def _place(self) -> None:
        """The map fills the page but for the title of what comes below; its labels follow it."""
        for w, box, top in self._blocks:
            box.setContentsMargins(*((0, 0, 0, 0) if w.isHidden() else (32, top, 32, 0)))
        room = self.scroll.viewport().height()
        self.map.setFixedHeight(max(430, room - (64 if self.map.ka is not None else 96)))
        w, h = self.scroll.viewport().width(), self.map.height()
        side = min(460, max(380, w // 3))
        self.names.setGeometry(32, 24, w - 96 - (side if self.times.isVisibleTo(self.map) else 0), 0)
        self.names.resize(self.names.width(), max(self.names.heightForWidth(self.names.width()), self.names.sizeHint().height() if self.names.width() > 600 else 0))
        width = min(self.names.width(), max(self.title.fontMetrics().horizontalAdvance(self.title.text()),
                                            self.subtitle.fontMetrics().horizontalAdvance(self.subtitle.text())) + 8)
        self.names.resize(width, self.names.heightForWidth(width))
        self.times.setGeometry(w - 32 - side, 18, side, max(self.times.heightForWidth(side), 1))
        self.caption.adjustSize()
        self.caption.move(32, h - self.caption.height() - 14)
        self.steps.setGeometry(0, 60, w, h - 60)

    def _focus(self, key: str) -> None:
        self.settings.focus = key
        self.settings_changed.emit()

    def _reference(self, key: str) -> None:
        self.settings.reference = key
        self.settings_changed.emit()
        self.reference_changed.emit()

    def _auto(self, *_a) -> None:
        self.settings.auto_start = self.auto.isChecked()
        self.settings_changed.emit()

    def show_lost(self, lost: list) -> None:
        rows = [f"{x.when:%d/%m %H:%M} · {x.track} · {x.laps} {'giro' if x.laps == 1 else 'giri'}" for x in lost]
        self.lost_note.setText("Ho trovato uscite con giri che mancano dalle tue sessioni o dai progressi:\n" + "\n".join(rows))
        self.lost_note.setMinimumHeight(self.lost_note.fontMetrics().lineSpacing() * (len(rows) + 1) + 4)
        self.lost_card.setVisible(bool(lost))
        self._place()

    def _mode(self, key: str) -> None:
        self.settings.audio_only = key == "audio"
        self.settings_changed.emit()

    def sync(self) -> None:
        self.reference.set_value(self.settings.reference)
        self.focus.set_value(self.settings.focus)
        self.mode.set_value("audio" if self.settings.audio_only else "hud")
        self.auto.setChecked(self.settings.auto_start)
        self.live.sync()

    def set_live(self, on: bool) -> None:
        self.live.setVisible(on)
        self.top_box.setVisible(not on)
        self.bar.setVisible(not on)
        self._place()

    def show_session(self, ka: KeyAnalysis, co: Coaching) -> None:
        self.title.setText(ka.key.track)
        self.subtitle.setText(key_text(ka))
        ref = ka.reference
        self.ref_time.setText(fmt_lap(ref.lap_time) if ref else "–")
        self.ref_title.setText("Il più veloce con la tua auto" if ka.rival else "Il tuo riferimento")
        alone = ("" if self.settings.reference == "self" else
                 f" · {fmt_lap(ka.lighter.lap_time)} di un altro pilota escluso: era più scarico di te" if ka.lighter else
                 " · con la tua auto non ho ancora visto nessuno più veloce")
        if ka.own_lighter is not None:
            alone = f" · il tuo {fmt_lap(ka.own_lighter.lap_time)} era più da scarico di ora" + ("" if not ka.lighter else alone)
        self.ref_note.setText("ancora nessun giro valido" if ref is None
                              else f"il tuo migliore: {fmt_lap(ka.own_best.lap_time)} · {ka.reference_source.rpartition(' · ')[2]}"
                              + (alone if ka.lighter or ka.own_lighter else "") if ka.rival
                              else f"il tuo miglior giro valido · {ka.reference_source}{alone}")
        self.ideal_time.setText(f"giro ideale {fmt_lap(ka.ideal.time)}" if ka.ideal else "")
        goal = ref.lap_time if ka.rival else ka.ideal.time if ka.ideal else None
        self.margin.setText(f"{signed(goal - ka.own_best.lap_time, 3)} s" if ref and goal is not None else "–")
        self.margin_note.setText("dal più veloce" if ka.rival else "con i tuoi tratti migliori")
        there = ref is not None
        self.times.setVisible(there)
        self.margin_row.setVisible(there and goal is not None)
        self.steps.setVisible(not there)
        losses = {s.corner.number: s.loss_vs_ref for s in ka.corner_summaries if s.loss_vs_ref is not None}
        self.map.set_data(ka, losses, [(it.corner, it.name, f"{signed(it.loss_s)} s",
                                        without_name(it.advice.text, it.name).replace(" km/h", "\u00a0km/h") if it.advice is not None else "Guarda la curva in «Analisi».")
                                       for it in co.plan])
        self.caption.setText("Più la traccia rossa è larga, più tempo perdi, in media nei tuoi giri validi. Verde: guadagni." if there else "")
        clear(self.plan_row)
        for it in co.plan:
            f, fl = card("card", (18, 14, 18, 16), 8)
            r = QHBoxLayout()
            r.addWidget(label(it.name, "h2"))
            r.addStretch(1)
            r.addWidget(label(f"{signed(it.loss_s)} s a giro", "loss"))
            fl.addLayout(r)
            if it.advice is not None:
                fl.addWidget(label(without_name(it.advice.text, it.name), "strong", wrap=True))
            fl.addWidget(label(f"Esercizio: {it.exercise}", "muted", wrap=True))
            fl.addStretch(1)
            b = QPushButton("Vedi la curva")
            b.clicked.connect(lambda _=False, n=it.corner: self.corner_opened.emit(n))
            fl.addWidget(b)
            self.plan_row.addWidget(f, 1)
        self.plan_note.setText("Le curve dove perdi più tempo, un esercizio ciascuna." if co.plan
                               else co.note or "Nessuna curva dove perdi tempo rispetto al riferimento.")
        self.improved.setVisible(bool(co.reinforcements))
        self.improved.setText("\n".join(f"✓ {r.text}" for r in co.reinforcements))
        self.laps_card.show()
        self.bars.set_laps([(str(lap.raw.lap_number), lap.lap_time, lap.valid, lap.is_reference) for lap in ka.laps])
        self.laps_note.setText(f"{len(ka.laps)} giri, {ka.n_valid_session} validi")
        self._place()


# --------------------------------------------------------------------------- analysis


class AnalysisPage(QWidget):
    export_requested = Signal()
    corner_renamed = Signal(object, int, str)        # KeyAnalysis, number, new name

    def __init__(self) -> None:
        super().__init__()
        self.keys: list[KeyAnalysis] = []
        self.coachings: dict[str, Coaching] = {}
        self.ka: KeyAnalysis | None = None
        self.cmp: Compared | None = None
        self.selected = -1
        self.rows: dict[int, CornerRow] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 22, 32, 20)
        lay.setSpacing(14)

        head = QHBoxLayout()
        names = QVBoxLayout()
        names.setSpacing(2)
        self.title = label("Analisi", "h1")
        self.subtitle = label("Apri una sessione per vedere dove guadagni e dove perdi.", "muted", wrap=True)
        names.addWidget(self.title)
        names.addWidget(self.subtitle)
        head.addLayout(names, 1)
        self.key_box = QComboBox()
        self.key_box.currentIndexChanged.connect(self._key_changed)
        self.cmp_label = label("Confronta con", "muted")
        self.cmp_box = QComboBox()
        self.cmp_box.setMinimumWidth(190)
        self.cmp_box.currentIndexChanged.connect(self._cmp_changed)
        self.export_btn = QPushButton("Esporta report")
        self.export_btn.clicked.connect(self.export_requested.emit)
        for w in (self.key_box, self.cmp_label, self.cmp_box, self.export_btn):
            head.addWidget(w)
        lay.addLayout(head)

        self.empty = EmptyState("Qui vedrai dove perdi tempo", [
            "Guida con il coach acceso, oppure apri una sessione da «Sessioni».",
            "Serve almeno un giro valido completo, dopo il riscaldamento.",
            "Troverai la pista a colori, i grafici e il perché di ogni curva."])
        lay.addWidget(self.empty, 1)
        self.body = QWidget()
        body = QHBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(18)

        left = QVBoxLayout()
        left.setSpacing(12)
        up = QHBoxLayout()
        up.setSpacing(14)
        lw = QWidget()
        lw.setFixedWidth(214)
        ll = QVBoxLayout(lw)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        k = label("Tempo perso, in media", "kicker")
        k.setContentsMargins(10, 0, 0, 6)
        ll.addWidget(k)
        self.list = QVBoxLayout()
        self.list.setSpacing(0)
        ll.addLayout(self.list)
        ll.addStretch(1)
        up.addWidget(lw)
        ml = QVBoxLayout()
        self.map = TrackMap()
        self.map.corner_clicked.connect(self.select_corner)
        ml.addWidget(self.map, 1)
        ml.addWidget(label("Rosso: perdi. Verde: guadagni. Più è largo, più conta.", "kicker"))
        up.addLayout(ml, 1)
        left.addLayout(up, 5)

        ch = QHBoxLayout()
        ch.setSpacing(16)
        self.lg_cmp = label("", "strong")
        self.lg_ref = label("", "ref")
        ch.addWidget(self.lg_cmp)
        ch.addWidget(self.lg_ref)
        self.cursor = label("", "muted")
        ch.addWidget(self.cursor)
        ch.addStretch(1)
        self.zoom = ChipChoice([("corner", "Curva"), ("line", "Traiettoria"), ("lap", "Tutto il giro")], "corner", lambda _k: self._view())
        ch.addWidget(self.zoom)
        left.addLayout(ch)
        self.charts = Charts()
        self.charts.hovered.connect(self._hover)
        left.addWidget(self.charts, 6)
        self.lines = LineView()
        self.lines.hide()
        left.addWidget(self.lines, 6)
        self.line_note = label("", wrap=True)
        self.line_note.hide()
        left.addWidget(self.line_note)
        body.addLayout(left, 1)

        dc, dl = card("panel", margins=(24, 18, 24, 18), spacing=8)
        dc.setFixedWidth(392)
        r = QHBoxLayout()
        self.c_name = label("", "h1")
        self.c_loss = label("", "midloss")
        self.rename_btn = QPushButton("Rinomina")
        self.rename_btn.setObjectName("small")
        self.rename_btn.clicked.connect(self._rename)
        r.addWidget(self.c_name)
        r.addWidget(self.rename_btn)
        r.addStretch(1)
        r.addWidget(self.c_loss)
        dl.addLayout(r)
        self.c_advice = label("", "h2", wrap=True)
        dl.addWidget(self.c_advice)
        self.c_note = label("", "muted", wrap=True)
        dl.addWidget(self.c_note)
        self.ruler = BrakeRuler()
        dl.addSpacing(4)
        dl.addWidget(self.ruler)
        self.c_why_title = label("Perché perdi tempo", "kicker")
        self.c_why = label("", wrap=True)
        dl.addWidget(self.c_why_title)
        dl.addWidget(self.c_why)
        self.c_proof = label("", "muted", wrap=True)
        dl.addWidget(self.c_proof)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(5)
        self.grid.setColumnStretch(0, 1)
        dl.addSpacing(4)
        dl.addLayout(self.grid)
        self.c_exercise = label("", "muted", wrap=True)
        dl.addSpacing(4)
        dl.addWidget(self.c_exercise)
        dl.addStretch(1)
        body.addWidget(dc)
        lay.addWidget(self.body, 1)
        self._show_body(False)

    def _show_body(self, on: bool) -> None:
        for w in (self.body, self.cmp_label, self.cmp_box):
            w.setVisible(on)
        self.empty.setVisible(not on)
        self.export_btn.setVisible(bool(self.keys))
        self.key_box.setVisible(len(self.keys) > 1)

    def show_analysis(self, sid: int, keys: list[KeyAnalysis], coachings: dict[str, Coaching]) -> None:
        self.keys, self.coachings, self.sid = keys, coachings, sid
        self.key_box.blockSignals(True)
        self.key_box.clear()
        for ka in keys:
            self.key_box.addItem(ka.key.as_text())
        self.key_box.blockSignals(False)
        self._key_changed(0)

    def _key_changed(self, i: int) -> None:
        self.ka = self.keys[i] if 0 <= i < len(self.keys) else None
        ka = self.ka
        if ka is None:
            self.title.setText("Analisi")
            self.subtitle.setText("In questa sessione non ci sono giri da analizzare.")
            self._show_body(False)
            return
        self.title.setText(f"{ka.key.track}, {ka.key.vehicle}")
        if ka.reference is None or not ka.corners:
            self.subtitle.setText(f"Sessione #{self.sid} · nessun giro valido completo: niente da confrontare.")
            self._show_body(False)
            return
        ideal = f" · ideale {fmt_lap(ka.ideal.time)}" if ka.ideal else ""
        self.subtitle.setText(f"Sessione #{self.sid} · riferimento {fmt_lap(ka.reference.lap_time)} "
                              f"({ka.reference_source}){ideal}"
                              + (f" · tu {fmt_lap(ka.own_best.lap_time)}" if ka.rival else ""))
        clear(self.list)
        self.rows = {}
        scale = max((abs(s.loss_vs_ref) for s in ka.corner_summaries if s.loss_vs_ref is not None), default=0.0)
        for s in sorted(ka.corner_summaries, key=lambda s: (s.loss_vs_ref is None, -(s.loss_vs_ref or 0.0))):
            row = CornerRow(s.corner.number, s.corner.name, s.loss_vs_ref, scale)
            row.clicked.connect(lambda _=False, n=s.corner.number: self.select_corner(n))
            self.rows[s.corner.number] = row
            self.list.addWidget(row)
        self.cmp_box.blockSignals(True)
        self.cmp_box.clear()
        for text, choice in Compared.choices(ka):
            self.cmp_box.addItem(text, choice)
        self.cmp_box.blockSignals(False)
        self.lg_ref.setText(f"riferimento {fmt_lap(ka.reference.lap_time)}")
        self._show_body(True)
        self.selected = -1
        self._cmp_changed()
        self.select_corner(next(iter(self.rows)))

    def _cmp_changed(self, *_a) -> None:
        self.cmp = Compared.build(self.ka, self.cmp_box.currentData())
        self.lg_cmp.setText("" if self.cmp is None else f"{self.cmp.label} {fmt_lap(self.cmp.time_s)}")
        self.map.set_data(self.ka, self.cmp)
        self.charts.set_data(self.ka, self.cmp)
        self.lines.set_data(self.ka, self.cmp)
        self._line_text()

    def select_corner(self, number: int) -> None:
        if number not in self.rows:
            return
        self.selected = number
        self.rows[number].setChecked(True)
        self.map.set_selected(number)
        s = next(s for s in self.ka.corner_summaries if s.corner.number == number)
        co = self.coachings[self.ka.key.as_id()]
        self.c_name.setText(s.corner.name)
        self.c_loss.setText("" if s.loss_vs_ref is None else f"{signed(s.loss_vs_ref)} s")
        restyle(self.c_loss, "midloss" if (s.loss_vs_ref or 0) > 0 else "midgain")
        self.c_note.setText(f"Misurato sui tuoi giri validi, confidenza {s.confidence * 100:.0f}%")
        m = s.ref
        self.ruler.set_points(s.brake_point_mean, m.brake_point)

        def n(v, unit, d=0):
            return "–" if v is None else f"{v:.{d}f} {unit}".replace(".", ",")

        clear(self.grid)
        rows = [("", "il più veloce" if self.ka.rival else "riferimento", "tu, in media"),
                ("Staccata", "senza freno" if m.brake_point is None else n(m.brake_point, "m"),
                 n(s.brake_point_mean, "m") + (f" ±{s.brake_point_std:.0f}" if s.brake_point_std is not None else "")),
                ("Velocità minima", n(m.vmin_kmh, "km/h"), n(s.vmin_mean, "km/h")),
                ("Marcia minima", "–" if m.min_gear is None else f"{m.min_gear}ª", ""),
                ("Gas", n(m.throttle_on, "m"), ""),
                ("Velocità d'uscita", n(m.exit_speed_kmh, "km/h"), "")]
        for i, (a, b, c) in enumerate(rows):
            for j, text in enumerate((a, b, c)):
                name = "kicker" if i == 0 else ("muted" if j == 0 else "" if j == 2 else "ref")
                self.grid.addWidget(label(text, name), i, j, Qt.AlignmentFlag.AlignLeft if j == 0
                                    else Qt.AlignmentFlag.AlignRight)
        adv = co.advice.get(number)
        why = M.cause_text(s.cause) if s.cause is not None and co.enough_laps else ""
        self.c_why.setText(why)
        self.c_why_title.setVisible(bool(why))
        self.c_why.setVisible(bool(why))
        proof = M.cause_proof(s.cause) if why else ""
        self.c_proof.setText(proof)
        self.c_proof.setVisible(bool(proof))
        text = (without_name(adv.text, s.corner.name) if adv is not None
                else co.note if not co.enough_laps else "Nessuna correzione qui: sei già vicino al tuo meglio."
                if (s.loss_vs_ref or 0.0) < 0.05
                else M.CAUSE_EXERCISES.get(s.cause.kind, "Confronta la tua linea con il riferimento in «Traiettoria».")
                if s.cause is not None else "Perdi tempo senza una causa chiara: confronta grafici e mappa.")
        self.c_advice.setText(text)
        self.c_exercise.setText(f"Esercizio: {adv.exercise}" if adv is not None else "")
        self._view()

    def _view(self) -> None:
        if self.ka is None or self.selected < 0:
            return
        s = next(s for s in self.ka.corner_summaries if s.corner.number == self.selected)
        length = float(self.ka.reference.d[-1])
        on_line = self.zoom.value() == "line"
        self.charts.setVisible(not on_line)
        self.lines.setVisible(on_line)
        self.line_note.setVisible(on_line)
        self.lines.set_corner(self.ka.corner_summaries.index(s))
        self._line_text()
        if self.zoom.value() == "lap":
            self.charts.set_view(0.0, length, [(str(c.number), c.apex_d) for c in self.ka.corners])
        else:
            start = s.corner.seg_start
            marks = [("apice", s.ref.apex if s.ref.apex is not None else s.corner.apex_d)]
            if s.ref.brake_point is not None:
                marks.append(("staccata rif.", s.ref.brake_point))
                start = min(start, s.ref.brake_point - 100.0)      # some straight before the braking point
            self.charts.set_view(max(0.0, start), min(length, s.corner.seg_end), marks)

    def _line_text(self) -> None:
        self.line_note.setText(self.lines.text())

    def _hover(self, d) -> None:
        self.map.set_cursor(d)
        self.cursor.setText(self.charts.cursor_text())

    def _rename(self) -> None:
        c = next(c for c in self.ka.corners if c.number == self.selected)
        name, ok = QInputDialog.getText(self, "Rinomina la curva", f"Nome della curva {c.number}:", text=c.name)
        name = name.strip()
        if ok and name and name != c.name:
            self.corner_renamed.emit(self.ka, c.number, name)


# --------------------------------------------------------------------------- progress


class ProgressPage(QWidget):
    key_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 22, 32, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        head.setSpacing(18)
        head.addWidget(label("Progressi", "h1"))
        self.key_box = QComboBox()
        self.key_box.currentIndexChanged.connect(lambda _i: self.key_requested.emit(self.key_box.currentData() or ""))
        head.addWidget(self.key_box)
        head.addStretch(1)
        lay.addLayout(head)
        self.driving = label("La sessione che stai guidando entra qui quando la termini.", "warn", wrap=True)
        self.driving.hide()
        lay.addWidget(self.driving)
        self.numbers = QWidget()
        nums = QHBoxLayout(self.numbers)
        nums.setContentsMargins(0, 0, 0, 0)
        nums.setSpacing(44)
        self.stats: dict[str, QLabel] = {}
        for key, text in (("best", "giro migliore"), ("typical", "giro tipico"), ("spread", "variazione tra i giri")):
            col = QVBoxLayout()
            col.setSpacing(0)
            self.stats[key] = label("", "big")
            col.addWidget(self.stats[key])
            col.addWidget(label(text, "muted"))
            nums.addLayout(col)
        nums.addStretch(1)
        lay.addWidget(self.numbers)
        self.summary = label("", "muted", wrap=True)
        lay.addWidget(self.summary)
        self.empty = EmptyState("Qui vedrai se migliori", ["Guida con il coach acceso."])
        lay.addWidget(self.empty, 1)
        self.chart_card, cl = card()
        key = QHBoxLayout()
        key.setSpacing(18)
        key.addWidget(label("▬ giro migliore", "strong"))
        key.addWidget(label("▬ giro tipico (mediana)", "muted"))
        key.addStretch(1)
        key.addWidget(label("Più in alto è più veloce", "muted"))
        cl.addLayout(key)
        self.chart = TrendChart()
        cl.addWidget(self.chart)
        lay.addWidget(self.chart_card)
        self.corner_card, dl = card()
        self.corner_title = label("", "h2")
        dl.addWidget(self.corner_title)
        self.table = table(["Curva", "Prima", "Ora", "Differenza"], (0,))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setMinimumHeight(300)
        dl.addWidget(self.table)
        lay.addWidget(self.corner_card)
        lay.addStretch(0)
        self.set_keys([])

    def _blank(self, title: str, steps: list[str]) -> None:
        self.empty.say(title, steps)
        self.empty.show()
        for w in (self.numbers, self.summary, self.chart_card, self.corner_card):
            w.hide()

    def set_keys(self, keys: list[str]) -> None:
        from coach_lmu.core.reference import RefKey
        self.key_box.blockSignals(True)
        self.key_box.clear()
        for k in keys:
            self.key_box.addItem(RefKey.from_id(k).as_text(), k)
        self.key_box.blockSignals(False)
        self.key_box.setVisible(bool(keys))
        self._blank("Qui vedrai se migliori", ["Guida con il coach acceso e fai almeno un giro valido.",
                                              "Torna un altro giorno con la stessa auto, pista e condizioni.",
                                              "Troverai come cambiano i tempi e le singole curve."])
        self.empty.setVisible(not keys)

    def show_progress(self, pr: Progress, driving: bool = False) -> None:
        self.driving.setVisible(driving)
        pts = pr.points
        for w in (self.numbers, self.summary, self.chart_card):
            w.setVisible(len(pts) > 1)
        self.empty.hide()
        self.corner_card.setVisible(bool(pr.corners))
        if len(pts) < 2:
            self._blank("Una sessione c'è, ne serve un'altra", ["Usa la stessa auto e la stessa pista, con condizioni e gomme uguali.",
                                                               "Fai almeno un giro valido con il coach acceso.",
                                                               "Qui vedrai come cambiano i tempi e le singole curve."])
            return
        a, b = pts[0], pts[-1]
        text = (f"Dalla sessione #{a.session_id} ({local_time(a.date)}) alla #{b.session_id} ({local_time(b.date)}): giro migliore "
                f"{signed(b.best - a.best, 3)} s, giro tipico {signed(b.typical - a.typical, 3)} s.")
        if a.spread is not None and b.spread is not None:
            text += f" Variazione tra i giri: da ±{a.spread:.2f} a ±{b.spread:.2f} s.".replace(".", ",").replace(" s,", " s.")
        if a.fuel is not None and b.fuel is not None and abs(a.fuel - b.fuel) > 0.1:
            text += f" Attenzione al peso: carburante {a.fuel:.0%} allora, {b.fuel:.0%} ora."
        self.summary.setText(text)
        for key, change in (("best", b.best - a.best), ("typical", b.typical - a.typical),
                            ("spread", None if a.spread is None or b.spread is None else b.spread - a.spread)):
            self.stats[key].setText("–" if change is None else f"{signed(change, 2 if key == 'spread' else 3)} s")
            restyle(self.stats[key], "big" if not change else "biggain" if change < 0 else "bigloss")
        self.chart.set_points(pts)
        self.corner_title.setText(f"Tempo tipico nelle curve, sessione #{a.session_id} e #{b.session_id}")
        self.table.setRowCount(len(pr.corners))
        for r, c in enumerate(pr.corners):
            for i, v in enumerate((c.name, f"{c.first:.2f} s".replace(".", ","), f"{c.last:.2f} s".replace(".", ","),
                                   f"{signed(c.change)} s")):
                it = item(v, i > 0)
                if i == 3 and abs(c.change) >= 0.005:
                    it.setForeground(GAIN if c.change < 0 else LOSS)
                self.table.setItem(r, i, it)


# --------------------------------------------------------------------------- sessions


class SessionsPage(QWidget):
    open_requested = Signal(int)
    selection_changed = Signal()
    COLUMNS = ["#", "Data", "Pista", "Auto", "Giri", "Migliore"]

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("page")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 22, 32, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label("Sessioni", "h1"))
        self.note = label("", "muted")
        names.addWidget(self.note)
        head.addLayout(names, 1)
        self.open_btn = QPushButton("Apri l'analisi")
        self.open_btn.setObjectName("primary")
        self.open_btn.clicked.connect(self._open)
        head.addWidget(self.open_btn)
        lay.addLayout(head)
        c, cl = card(margins=(8, 6, 8, 8))
        self.table = table(self.COLUMNS, (2, 3))
        self.table.itemSelectionChanged.connect(self._selected)
        self.table.cellDoubleClicked.connect(lambda *_: self._open())
        cl.addWidget(self.table)
        lay.addWidget(c, 3)
        self.list_card = c
        self.empty = EmptyState("Qui trovi tutte le tue uscite", ["Guida con il coach acceso: la sessione si salva da sola.",
                                                                 "Scegline una per vedere i suoi giri.", "Doppio clic per aprire l'analisi."])
        lay.addWidget(self.empty, 5)
        c2, l2 = card(margins=(8, 12, 8, 8))
        self.lap_card = c2
        self.lap_title = label("", "h2")
        self.lap_title.setContentsMargins(8, 0, 0, 0)
        l2.addWidget(self.lap_title)
        self.bars = LapBars()
        self.bars.setMinimumHeight(96)
        l2.addWidget(self.bars)
        self.laps = table(["Giro", "Tempo", "Dal migliore", "Settore 1", "Settore 2", "Settore 3", "Stato"], (6,))
        self.laps.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        l2.addWidget(self.laps, 1)
        lay.addWidget(c2, 4)

    def refresh(self) -> list[int]:
        """Reload from the database; returns the session ids, newest first."""
        from coach_lmu.storage.db import Database
        db = Database(paths.database_path())
        try:
            rows = [(s, db.laps(s["id"])) for s in reversed(db.sessions())]
        finally:
            db.close()
        self._laps = {s["id"]: laps for s, laps in rows}
        self.table.setRowCount(len(rows))
        for r, (s, laps) in enumerate(rows):
            values = (str(s["id"]), local_time(s["recorded_at"]), s["track_name"], s["vehicle_name"], str(len(laps)),
                      fmt_lap(self._best(laps)))
            for c, v in enumerate(values):
                self.table.setItem(r, c, item(v, c >= 4, s["id"]))
        self.note.setText(f"{len(rows)} salvate su questo PC, la più recente in alto" if rows
                          else "Nessuna sessione ancora")
        self.empty.setVisible(not rows)
        for w in (self.list_card, self.lap_card, self.open_btn):
            w.setVisible(bool(rows))
        self._selected()
        return [s["id"] for s, _ in rows]

    @staticmethod
    def _best(laps) -> float | None:
        return min((lap["lap_time"] for lap in laps if not lap["invalidated"] and lap["lap_time"] > 0), default=None)

    def selected(self) -> int | None:
        items = self.table.selectedItems()
        return int(items[0].data(Qt.ItemDataRole.UserRole)) if items else None

    def _selected(self) -> None:
        laps = self._laps.get(self.selected(), [])
        best = self._best(laps)
        self.lap_title.setText(f"I giri della sessione #{self.selected()}" if laps else "Scegli una sessione per vedere i suoi giri")
        self.bars.set_laps([(str(x["lap_number"] - 1), x["lap_time"], not x["invalidated"] and x["lap_time"] > 0, x["lap_time"] == best)
                            for x in laps])
        self.bars.setVisible(best is not None)
        self.laps.setVisible(bool(laps))
        self.laps.setRowCount(len(laps))
        for r, lap in enumerate(laps):
            t, s1, s2 = lap["lap_time"], lap["sector1"], lap["sector2"]
            ok = not lap["invalidated"] and t > 0
            sectors = (s1, s2 - s1, t - s2) if t > 0 and 0 < s1 < s2 < t else (None, None, None)
            # the database counts completed laps; the analysis (and the game) number them from 0
            values = [str(lap["lap_number"] - 1), fmt_lap(t), f"{signed(t - best, 3)}" if ok and best else "–",
                      *(("–" if v is None else f"{v:.3f}") for v in sectors),
                      "migliore" if ok and t == best else ("" if ok else "invalidato")]
            for c, v in enumerate(values):
                self.laps.setItem(r, c, item(v, 0 < c < 6))
        self.selection_changed.emit()

    def _open(self) -> None:
        sid = self.selected()
        if sid is not None and self.open_btn.isEnabled():
            self.open_requested.emit(sid)


# --------------------------------------------------------------------------- settings


class SettingsPage(QWidget):
    changed = Signal()
    voice_test_requested = Signal()
    beep_test_requested = Signal(str)
    update_check_requested = Signal()
    update_requested = Signal()
    arrange_toggled = Signal(bool)
    reset_requested = Signal()
    folder_requested = Signal()

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 22, 32, 20)
        lay.setSpacing(16)
        lay.addWidget(label("Impostazioni", "h1"))

        g = self._section(lay, "Voce")
        self.voice_mode = ChipChoice([("cues", "Frasi e parole brevi"), ("words", "Solo parole brevi"),
                                      ("straights", "Solo frasi"), ("off", "Spenta")], "cues", self._voice)
        self._row(g, "Prima delle curve", self.voice_mode)
        self.voice_after = ChipChoice([("on", "Quanto manca all'obiettivo"), ("off", "Solo «bravo»")], "on", self._after)
        self._row(g, "Dopo le curve", self.voice_after)
        self.voice_corners = ChipChoice([("1", "1"), ("3", "3"), ("5", "5")], "3", self._corners)
        self._row(g, "Curve su cui lavorare", self.voice_corners)
        self._row(g, "", label("Le frasi arrivano solo in rettilineo. Dopo un errore grosso o con le gomme fredde il coach tace. "
                               "Gli argomenti li scegli in «In pista».", "muted", wrap=True))
        self.traffic = ChipChoice([("off", "No"), ("classes", "Classi più veloci in arrivo"),
                                   ("all", "Anche auto affiancate (sperimentale)")], settings.traffic, self._traffic)
        self._row(g, "Traffico", self.traffic)
        self.pit_wall = ChipChoice([("on", "Avvisi a voce"), ("off", "No")], "on", self._pit_wall)
        self._row(g, "Muretto in gara", self.pit_wall)
        self.voice_combo = QComboBox()
        self.voice_test = QPushButton("▶  Prova la voce")
        self.voice_test.clicked.connect(self.voice_test_requested.emit)
        self._row(g, "Voce", self.voice_combo, self.voice_test)
        self.voice_volume, self.voice_volume_text = self._slider(0, 100)
        self._row(g, "Volume della voce", self.voice_volume, self.voice_volume_text)
        self.voice_note = label("", "muted", wrap=True)
        self.voice_note.hide()
        self._row(g, "", self.voice_note)
        self.fill_voices()

        g = self._section(lay, "Segnali acustici")
        self.beep_brake, self.beep_gas = chip("Frenata", settings.beep_brake), chip("Ritorno sul gas", settings.beep_gas)
        for b in (self.beep_brake, self.beep_gas):
            b.toggled.connect(self._changed)
        self._row(g, "Suona per", self.beep_brake, self.beep_gas)
        self.beep_where = ChipChoice([("all", "Tutte le curve"), ("worst", "Le 5 dove perdi di più"),
                                      ("custom", "Le scelgo io")], settings.beep_where, self._beep_where)
        self._row(g, "In quali curve", self.beep_where)
        self.track, self.corner_chips = "", {}
        self.corner_box = QWidget()
        self.corner_grid = QGridLayout(self.corner_box)
        self.corner_grid.setContentsMargins(0, 0, 0, 0)
        self.corner_grid.setSpacing(8)
        self.corner_note = label("", "muted", wrap=True)
        self._row(g, "", self.corner_note)
        self._row(g, "", self.corner_box)
        self.beep_volume, self.beep_volume_text = self._slider(0, 100)
        self.beep_test, self.gas_test = QPushButton("▶  Frenata"), QPushButton("▶  Gas")
        self.beep_test.clicked.connect(lambda: self.beep_test_requested.emit("brake"))
        self.gas_test.clicked.connect(lambda: self.beep_test_requested.emit("gas"))
        self._row(g, "Volume dei beep", self.beep_volume, self.beep_volume_text, self.beep_test, self.gas_test)
        self.reaction, self.reaction_text = self._slider(0, 60)
        self._row(g, "Anticipo (tempo di reazione)", self.reaction, self.reaction_text)
        self._row(g, "", label("I beep arrivano questo tempo prima del punto del riferimento. Quello del gas è più acuto e breve, "
                               "e tace se stai già accelerando.", "muted", wrap=True))

        g = self._section(lay, "HUD in gioco")
        self.profile = ChipChoice(list(PROFILES.items()), settings.profile, self._profile)
        self._row(g, "Profilo", self.profile)
        self._row(g, "", label("Ogni profilo ricorda i suoi riquadri, le posizioni e l'opacità. Puoi cambiarlo anche con il coach acceso.",
                               "muted", wrap=True))
        self.element_chips, self.element_opacity = {}, {}
        box = QWidget()
        bl = QGridLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        for i, (key, cls) in enumerate((k, c) for k, c in ELEMENTS.items()):
            b = chip("Muretto, solo in gara" if key == "wall" else cls.label, self._is_on(key))
            b.toggled.connect(self._changed)
            b.setMinimumHeight(36)                           # thirteen rows: they must not be squeezed
            self.element_chips[key] = b
            s, t = self._slider(20, 100)
            s.setAccessibleName(f"Opacità di {cls.label}")
            s.valueChanged.connect(self._changed)
            self.element_opacity[key] = (s, t)
            bl.addWidget(b, i, 0)
            bl.addWidget(s, i, 1)
            bl.addWidget(t, i, 2)
        bl.setColumnStretch(1, 1)
        box.setProperty("wide", True)
        self._row(g, "Riquadri e opacità", box)
        self.opacity, self.opacity_text = self._slider(20, 100)
        self._row(g, "Opacità di tutti", self.opacity, self.opacity_text)
        self.scale, self.scale_text = self._slider(60, 200)
        self._row(g, "Dimensione", self.scale, self.scale_text)
        self.audio_only = chip("Solo audio, per la VR (niente HUD)", settings.audio_only)
        self.audio_only.toggled.connect(self._changed)
        self._row(g, "Visore", self.audio_only)
        self.arrange = chip("Sposta gli elementi…")
        self.arrange.toggled.connect(self._arrange)
        reset = QPushButton("Rimetti al loro posto")
        reset.clicked.connect(self.reset_requested.emit)
        self._row(g, "Posizione", self.arrange, reset)
        self._row(g, "", label(FULLSCREEN_NOTE, "warn", wrap=True))

        g = self._section(lay, "Aggiornamenti")
        self.update_btn = QPushButton("Cerca aggiornamenti")
        self.update_btn.clicked.connect(self._update_clicked)
        self.update_note = label(f"Hai la versione {__version__}.", "muted", wrap=True)
        self._row(g, "Nuove versioni", self.update_btn)
        self._row(g, "", self.update_note)
        self.auto_update = chip("Controlla all'avvio", settings.check_updates)
        self.auto_update.clicked.connect(self._auto_update)
        self._row(g, "Automatico", self.auto_update)
        self.update_ready = False

        g = self._section(lay, "Dati")
        folder = QPushButton("Apri la cartella dei dati")
        folder.clicked.connect(self.folder_requested.emit)
        self._row(g, "Solo su questo PC", folder)
        self._row(g, "", label(f"{paths.data_dir()} · versione {__version__}", "muted", wrap=True))
        lay.addStretch(1)
        self.sync()
        self.voice_combo.currentIndexChanged.connect(self._changed)
        self.opacity.valueChanged.connect(self._all_opacity)
        for s in (self.reaction, self.scale, self.beep_volume, self.voice_volume):
            s.valueChanged.connect(self._changed)

    def _update_clicked(self) -> None:
        (self.update_requested if self.update_ready else self.update_check_requested).emit()

    def _auto_update(self, *_a) -> None:
        self.settings.check_updates = self.auto_update.isChecked()
        self.changed.emit()

    def show_update(self, text: str, version: str | None = None) -> None:
        """``version``: ready to install with the same button."""
        self.update_ready = version is not None
        self.update_btn.setText(f"⬇  Aggiorna alla {version}" if version else "Cerca aggiornamenti")
        self.update_note.setText(text)

    def _section(self, lay, title: str) -> QGridLayout:
        c, cl = card()
        cl.addWidget(label(title, "h2"))
        g = QGridLayout()
        g.setHorizontalSpacing(20)
        g.setVerticalSpacing(12)
        g.setColumnMinimumWidth(0, 220)
        g.setColumnStretch(1, 1)
        cl.addLayout(g)
        lay.addWidget(c)
        return g

    @staticmethod
    def _row(g: QGridLayout, text: str, *widgets: QWidget) -> None:
        r = g.rowCount()
        if text:
            g.addWidget(label(text, "muted"), r, 0)
        row = QHBoxLayout()
        row.setSpacing(10)
        for i, w in enumerate(widgets):
            grows = isinstance(w, (QSlider, QComboBox, ChipChoice)) or w.property("wide") or (not text and i == 0)
            row.addWidget(w, 1 if grows else 0)
        if not any(row.stretch(i) for i in range(row.count())):
            row.addStretch(1)
        g.addLayout(row, r, 1)

    @staticmethod
    def _slider(lo: int, hi: int):
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(lo, hi)
        t = label("", "h2")
        t.setFixedWidth(64)
        t.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return s, t

    def fill_voices(self) -> None:
        from coach_lmu.ui.audio import italian_voices
        self.voice_combo.blockSignals(True)
        self.voice_combo.clear()
        self.voice_combo.addItem("Automatica (la più naturale installata)", "")
        for o in italian_voices():
            self.voice_combo.addItem(o.label, o.key)
        self.voice_combo.setCurrentIndex(max(self.voice_combo.findData(self.settings.voice_name), 0))
        self.voice_combo.blockSignals(False)

    def show_voice(self, text: str) -> None:
        self.voice_note.setText(text)
        self.voice_note.show()

    def _texts(self) -> None:
        self.reaction_text.setText(f"{self.reaction.value() / 100:.2f} s".replace(".", ","))
        self.opacity_text.setText(f"{self.opacity.value()}%")
        self.scale_text.setText(f"{self.scale.value()}%")
        for w, t in ((self.beep_volume, self.beep_volume_text), (self.voice_volume, self.voice_volume_text)):
            t.setText(f"{w.value()}%" if w.value() else "muto")
        for key, (w, t) in self.element_opacity.items():
            t.setText(f"{w.value()}%")
            for x in (w, t):
                x.setVisible(self.element_chips[key].isChecked())

    def sync(self) -> None:
        """Show the settings (they also change from the home page and while driving)."""
        s = self.settings
        self.traffic.set_value(s.traffic)
        self.pit_wall.set_value("on" if s.pit_wall else "off")
        self.voice_mode.set_value("off" if not s.voice else "straights" if not s.voice_cues else "cues" if s.voice_sentences
                                  else "words")
        self.voice_after.set_value("on" if s.voice_after else "off")
        self.voice_corners.set_value(str(s.voice_corners))
        pairs = [(self.reaction, round(s.reaction_time_s * 100)), (self.opacity, round(s.opacity * 100)),
                 (self.scale, round(s.scale * 100)), (self.beep_volume, round(s.beep_volume * 100)),
                 (self.voice_volume, round(s.voice_volume * 100))]
        pairs += [(w, round(s.opacity_of(k) * 100)) for k, (w, _t) in self.element_opacity.items()]
        for w, v in pairs:
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        self.profile.set_value(s.profile)
        self.beep_where.set_value(s.beep_where)
        self._show_corners()
        for w, on in [(self.audio_only, s.audio_only), (self.beep_brake, s.beep_brake), (self.beep_gas, s.beep_gas)] + [(b, self._is_on(k)) for k, b in self.element_chips.items()]:
            w.blockSignals(True)
            w.setChecked(on)
            w.blockSignals(False)
        self._texts()

    def _is_on(self, key: str) -> bool:
        return self.settings.wall_box if key == "wall" else key in self.settings.elements

    def _profile(self, key: str) -> None:
        self.settings.use_profile(key)
        self.sync()
        self.changed.emit()

    def _all_opacity(self, *_a) -> None:
        self.settings.opacity = self.opacity.value() / 100
        self.settings.opacities.clear()
        self.sync()
        self.changed.emit()

    def _beep_where(self, key: str) -> None:
        self.settings.beep_where = key
        self._show_corners()
        self.changed.emit()

    def set_corners(self, track: str, name: str, corners: list[tuple[int, str]]) -> None:
        """The corners to choose from: those of the last session."""
        self.track = track
        while self.corner_grid.count():
            self.corner_grid.takeAt(0).widget().deleteLater()
        self.corner_chips = {}
        for i, (number, text) in enumerate(corners):
            b = chip(text, number in self.settings.beep_corners.get(track, []))
            b.toggled.connect(self._corner_toggled)
            self.corner_chips[number] = b
            self.corner_grid.addWidget(b, i // 5, i % 5)
        self._track_name = name
        self._show_corners()

    def _show_corners(self) -> None:
        custom = self.settings.beep_where == "custom"
        self.corner_box.setVisible(custom and bool(self.corner_chips))
        self.corner_note.setVisible(self.settings.beep_where != "all")
        none = "Finché non ne scegli nessuna, suona in tutte."
        self.corner_note.setText(
            "Cambiano da sole a ogni giro. All'inizio, senza giri da confrontare, suona in tutte." if not custom else
            f"{self._track_name}, la pista dell'ultima sessione. {none}" if self.corner_chips else
            "Le curve da scegliere compaiono dopo la prima sessione analizzata. Fino ad allora suona in tutte.")

    def _corner_toggled(self, *_a) -> None:
        self.settings.beep_corners[self.track] = [n for n, b in self.corner_chips.items() if b.isChecked()]
        self.changed.emit()

    def _traffic(self, key: str) -> None:
        self.settings.traffic = key
        self.changed.emit()

    def _pit_wall(self, key: str) -> None:
        self.settings.pit_wall = key == "on"
        self.changed.emit()

    def _voice(self, key: str) -> None:
        self.settings.voice = key != "off"
        if key != "off":
            self.settings.voice_cues = key in ("cues", "words")
            self.settings.voice_sentences = key != "words"
        self.changed.emit()

    def _after(self, key: str) -> None:
        self.settings.voice_after = key == "on"
        self.changed.emit()

    def _corners(self, key: str) -> None:
        self.settings.voice_corners = int(key)
        self.changed.emit()

    def _arrange(self, on: bool) -> None:
        self.arrange.setText("Fatto: blocca gli elementi" if on else "Sposta gli elementi…")
        self.arrange_toggled.emit(on)

    def _changed(self, *_a) -> None:
        s = self.settings
        s.reaction_time_s = self.reaction.value() / 100
        s.scale = self.scale.value() / 100
        s.opacities = {k: w.value() / 100 for k, (w, _t) in self.element_opacity.items()
                       if w.value() != self.opacity.value()}
        s.beep_brake, s.beep_gas = self.beep_brake.isChecked(), self.beep_gas.isChecked()
        s.beep_volume, s.voice_volume = self.beep_volume.value() / 100, self.voice_volume.value() / 100
        s.audio_only = self.audio_only.isChecked()
        s.voice_name = self.voice_combo.currentData() or ""
        s.elements = [k for k, b in self.element_chips.items() if b.isChecked() and k != "wall"]
        s.wall_box = self.element_chips["wall"].isChecked()
        self._texts()
        self.changed.emit()
