"""The pages of the main window. They only show data and emit signals; ``main_window`` does the work."""

from __future__ import annotations

from datetime import datetime, timezone

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QGridLayout, QHBoxLayout, QHeaderView, QInputDialog,
                               QPushButton, QScrollArea, QSlider, QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from coach_lmu import __version__
from coach_lmu.coaching import messages_it as M
from coach_lmu.coaching.session_plan import Coaching
from coach_lmu.core.analysis import KeyAnalysis
from coach_lmu.core.progress import Progress
from coach_lmu.storage import paths
from coach_lmu.ui.charts import Charts, Compared, CornerRow, LapBars, LineView, TrackMap, TrendChart, fmt_lap, signed
from coach_lmu.ui.live_panel import LivePanel
from coach_lmu.ui.overlay import ELEMENTS, FULLSCREEN_NOTE, OverlaySettings
from coach_lmu.ui.theme import GAIN, LOSS
from coach_lmu.ui.widgets import ChipChoice, card, chip, clear, label, restyle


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
    lost_accepted = Signal()
    lost_ignored = Signal()
    start_requested = Signal()
    diagnose_requested = Signal()
    corner_opened = Signal(int)
    settings_changed = Signal()
    reference_changed = Signal()

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 22, 26, 22)
        lay.setSpacing(16)

        self.live = LivePanel(settings)
        self.live.hide()
        lay.addWidget(self.live)

        self.lost_card, bl = card()
        self.lost_note = label("", wrap=True)
        bl.addWidget(self.lost_note)
        br = QHBoxLayout()
        self.lost_add = QPushButton("Aggiungi alle sessioni")
        self.lost_add.clicked.connect(self.lost_accepted.emit)
        self.lost_skip = QPushButton("Non chiedermelo più")
        self.lost_skip.clicked.connect(self.lost_ignored.emit)
        for b in (self.lost_add, self.lost_skip):
            br.addWidget(b)
        br.addStretch(1)
        bl.addLayout(br)
        self.lost_card.hide()
        lay.addWidget(self.lost_card)

        top = QHBoxLayout()
        top.setSpacing(16)
        self.hero, h = card("hero", (24, 20, 24, 22), 6)
        h.addWidget(label("PRONTO A GIRARE", "kicker"))
        self.title = label("Benvenuto", "h1", wrap=True)
        self.subtitle = label("Entra in pista con LMU: dopo il riscaldamento (uscita dai box e 4 giri) "
                              "il primo giro valido diventa il tuo riferimento.", "muted", wrap=True)
        h.addWidget(self.title)
        h.addWidget(self.subtitle)
        h.addSpacing(10)
        h.addWidget(label("CHI VUOI SEGUIRE", "kicker"))
        self.reference = ChipChoice([("fastest", "Il più veloce con la tua auto"), ("self", "Me stesso")],
                                    settings.reference, self._reference)
        h.addWidget(self.reference)
        h.addSpacing(10)
        h.addWidget(label("SU COSA LAVORI OGGI", "kicker"))
        self.focus = ChipChoice(list(M.FOCUS_LABELS.items()), settings.focus, self._focus)
        h.addWidget(self.focus)
        h.addSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.start_btn = QPushButton("▶  Avvia il coach")
        self.start_btn.setObjectName("primary")
        self.start_btn.clicked.connect(self.start_requested.emit)
        self.diag_btn = QPushButton("Verifica connessione a LMU")
        self.diag_btn.clicked.connect(self.diagnose_requested.emit)
        self.mode = ChipChoice([("hud", "HUD + audio"), ("audio", "Solo audio (VR)")], "hud", self._mode)
        row.addWidget(self.start_btn)
        row.addWidget(self.mode)
        row.addWidget(self.diag_btn)
        h.addLayout(row)
        self.auto = chip("Parte e si ferma da solo", settings.auto_start)
        self.auto.setToolTip("Parte quando esci dai box e si ferma quando torni: Coach LMU deve restare aperto.")
        self.auto.clicked.connect(self._auto)
        row2 = QHBoxLayout()
        row2.addWidget(self.auto)
        row2.addWidget(label("Lascia aperto Coach LMU, anche ridotto a icona.", "muted", wrap=True), 1)
        h.addLayout(row2)
        h.addStretch(1)
        top.addWidget(self.hero, 5)

        side = QVBoxLayout()
        side.setSpacing(16)
        c1, l1 = card()
        self.ref_title = label("IL TUO RIFERIMENTO", "kicker")
        l1.addWidget(self.ref_title)
        self.ref_time = label("–", "big")
        self.ref_note = label("ancora nessun giro valido", "muted", wrap=True)
        l1.addWidget(self.ref_time)
        l1.addWidget(self.ref_note)
        side.addWidget(c1)
        two = QHBoxLayout()
        two.setSpacing(16)
        c2, l2 = card()
        l2.addWidget(label("GIRO IDEALE", "kicker"))
        self.ideal_time = label("–", "mid")
        l2.addWidget(self.ideal_time)
        l2.addWidget(label("i tuoi tratti migliori", "muted", wrap=True))
        c3, l3 = card()
        l3.addWidget(label("MARGINE", "kicker"))
        self.margin = label("–", "midgain")
        l3.addWidget(self.margin)
        self.margin_note = label("già dimostrato da te", "muted", wrap=True)
        l3.addWidget(self.margin_note)
        two.addWidget(c2)
        two.addWidget(c3)
        side.addLayout(two)
        top.addLayout(side, 3)
        self.top_box = QWidget()
        self.top_box.setLayout(top)
        top.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.top_box)

        self.plan_card, pl = card()
        pl.addWidget(label("Piano per la prossima sessione", "h2"))
        self.plan_note = label("Dopo almeno 3 giri validi trovi qui le 3 curve dove perdi più tempo, con un "
                               "esercizio ciascuna.", "muted", wrap=True)
        pl.addWidget(self.plan_note)
        self.improved = label("", "gain", wrap=True)
        self.improved.hide()
        pl.addWidget(self.improved)
        self.plan_row = QHBoxLayout()
        self.plan_row.setSpacing(12)
        pl.addLayout(self.plan_row)
        lay.addWidget(self.plan_card)

        self.laps_card, ll = card()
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
        self.sync()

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

    def show_session(self, ka: KeyAnalysis, co: Coaching) -> None:
        self.title.setText(ka.key.track)
        self.subtitle.setText(key_text(ka))
        ref = ka.reference
        self.ref_time.setText(fmt_lap(ref.lap_time) if ref else "–")
        self.ref_title.setText("IL PIÙ VELOCE" if ka.rival else "IL TUO RIFERIMENTO")
        alone = ("" if self.settings.reference == "self" else
                 f" · {fmt_lap(ka.lighter.lap_time)} di un altro pilota escluso: era più scarico di te" if ka.lighter else
                 " · con la tua auto non ho ancora visto nessuno più veloce")
        if ka.own_lighter is not None:
            alone = f" · il tuo {fmt_lap(ka.own_lighter.lap_time)} era più da scarico di ora" + ("" if not ka.lighter else alone)
        self.ref_note.setText("ancora nessun giro valido" if ref is None
                              else f"il tuo migliore: {fmt_lap(ka.own_best.lap_time)} · {ka.reference_source.rpartition(' · ')[2]}"
                              + (alone if ka.lighter or ka.own_lighter else "") if ka.rival
                              else f"il tuo miglior giro valido · {ka.reference_source}{alone}")
        self.ideal_time.setText(fmt_lap(ka.ideal.time) if ka.ideal else "–")
        goal = ref.lap_time if ka.rival else ka.ideal.time if ka.ideal else None
        self.margin.setText(f"{signed(goal - ka.own_best.lap_time, 3)} s" if ref and goal is not None else "–")
        self.margin_note.setText("dal più veloce" if ka.rival else "già dimostrato da te")
        clear(self.plan_row)
        for it in co.plan:
            f, fl = card("inner", (14, 12, 14, 14), 8)
            r = QHBoxLayout()
            r.addWidget(label(it.name, "mid"))
            r.addStretch(1)
            r.addWidget(label(f"{signed(it.loss_s)} s a giro", "loss"))
            fl.addLayout(r)
            if it.advice is not None:
                fl.addWidget(label(without_name(it.advice.text, it.name), "muted", wrap=True))
            fl.addWidget(label("ESERCIZIO", "kicker"))
            fl.addWidget(label(it.exercise, wrap=True))
            fl.addStretch(1)
            b = QPushButton("Vedi la curva")
            b.clicked.connect(lambda _=False, n=it.corner: self.corner_opened.emit(n))
            fl.addWidget(b)
            self.plan_row.addWidget(f, 1)
        self.plan_note.setText("Le curve dove perdi più tempo, un esercizio ciascuna." if co.plan
                               else co.note or "Nessuna curva dove perdi tempo rispetto al riferimento.")
        self.improved.setVisible(bool(co.reinforcements))
        self.improved.setText("\n".join(f"★ {r.text}" for r in co.reinforcements))
        self.laps_card.show()
        self.bars.set_laps([(str(lap.raw.lap_number), lap.lap_time, lap.valid, lap.is_reference) for lap in ka.laps])
        self.laps_note.setText(f"{len(ka.laps)} giri · {ka.n_valid_session} validi")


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
        lay.setContentsMargins(26, 20, 26, 20)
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

        self.body = QWidget()
        body = QHBoxLayout(self.body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(14)
        left, ll = card(margins=(10, 12, 10, 12), spacing=2)
        left.setFixedWidth(236)
        k = label("CURVE · TEMPO PERSO (MEDIA)", "kicker")
        k.setContentsMargins(6, 0, 0, 6)
        ll.addWidget(k)
        self.list = QVBoxLayout()
        self.list.setSpacing(1)
        ll.addLayout(self.list)
        ll.addStretch(1)
        body.addWidget(left)

        right = QVBoxLayout()
        right.setSpacing(14)
        up = QHBoxLayout()
        up.setSpacing(14)
        mc, ml = card(margins=(12, 12, 12, 10))
        ml.addWidget(label("DOVE GUADAGNI E PERDI", "kicker"))
        self.map = TrackMap()
        self.map.corner_clicked.connect(self.select_corner)
        ml.addWidget(self.map, 1)
        leg = QHBoxLayout()
        leg.setSpacing(14)
        for text, name in (("■ guadagni", "gain"), ("■ perdi", "loss"), ("■ uguale", "muted")):
            leg.addWidget(label(text, name))
        leg.addStretch(1)
        ml.addLayout(leg)
        up.addWidget(mc, 1)

        dc, dl = card(margins=(16, 14, 16, 14), spacing=8)
        dc.setFixedWidth(330)
        r = QHBoxLayout()
        self.c_name = label("", "mid")
        self.c_loss = label("", "midloss")
        self.rename_btn = QPushButton("Rinomina")
        self.rename_btn.setObjectName("small")
        self.rename_btn.clicked.connect(self._rename)
        r.addWidget(self.c_name)
        r.addWidget(self.rename_btn)
        r.addStretch(1)
        r.addWidget(self.c_loss)
        dl.addLayout(r)
        self.c_note = label("", "muted", wrap=True)
        dl.addWidget(self.c_note)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(4)
        self.grid.setColumnStretch(0, 1)
        dl.addLayout(self.grid)
        self.c_why_title = label("Perché perdi tempo", "kicker")
        self.c_why = label("", wrap=True)
        dl.addWidget(self.c_why_title)
        dl.addWidget(self.c_why)
        ac, al = card("advice", (12, 10, 12, 10), 4)
        al.addWidget(label("Il consiglio", "accent"))
        self.c_advice = label("", wrap=True)
        al.addWidget(self.c_advice)
        dl.addWidget(ac)
        self.c_exercise = label("", "muted", wrap=True)
        dl.addWidget(self.c_exercise)
        dl.addStretch(1)
        up.addWidget(dc)
        right.addLayout(up)

        cc, cl = card(margins=(12, 10, 12, 8))
        ch = QHBoxLayout()
        ch.setSpacing(16)
        self.lg_cmp = label("", "accent")
        self.lg_ref = label("")
        self.lg_ref.setStyleSheet("color: #5aa9ff")
        ch.addWidget(self.lg_cmp)
        ch.addWidget(self.lg_ref)
        ch.addStretch(1)
        self.cursor = label("", "muted")
        ch.addWidget(self.cursor)
        self.zoom = ChipChoice([("corner", "Curva"), ("line", "Traiettoria"), ("lap", "Tutto il giro")], "corner", lambda _k: self._view())
        ch.addWidget(self.zoom)
        cl.addLayout(ch)
        self.charts = Charts()
        self.charts.hovered.connect(self._hover)
        cl.addWidget(self.charts, 1)
        self.lines = LineView()
        self.lines.hide()
        cl.addWidget(self.lines, 1)
        self.line_note = label("", wrap=True)
        self.line_note.hide()
        cl.addWidget(self.line_note)
        right.addWidget(cc, 1)
        body.addLayout(right, 1)
        lay.addWidget(self.body, 1)
        self._show_body(False)

    def _show_body(self, on: bool) -> None:
        for w in (self.body, self.cmp_label, self.cmp_box):
            w.setVisible(on)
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
        self.title.setText(f"{ka.key.track} · {ka.key.vehicle}")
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
        self.lg_ref.setText(f"▬ riferimento {fmt_lap(ka.reference.lap_time)}")
        self._show_body(True)
        self.selected = -1
        self._cmp_changed()
        self.select_corner(next(iter(self.rows)))

    def _cmp_changed(self, *_a) -> None:
        self.cmp = Compared.build(self.ka, self.cmp_box.currentData())
        self.lg_cmp.setText("" if self.cmp is None else f"▬ {self.cmp.label} {fmt_lap(self.cmp.time_s)}")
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
        self.c_note.setText(f"media dei tuoi giri validi · confidenza {s.confidence * 100:.0f}%")
        m = s.ref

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
                name = "kicker" if i == 0 else ("muted" if j != 1 else "")
                self.grid.addWidget(label(text, name), i, j, Qt.AlignmentFlag.AlignLeft if j == 0
                                    else Qt.AlignmentFlag.AlignRight)
        adv = co.advice.get(number)
        why = M.cause_text(s.cause) if s.cause is not None and co.enough_laps else ""
        self.c_why.setText(why)
        self.c_why_title.setVisible(bool(why))
        self.c_why.setVisible(bool(why))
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
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(14)
        lay.addWidget(label("Progressi", "h1"))
        self.key_box = QComboBox()
        self.key_box.currentIndexChanged.connect(lambda _i: self.key_requested.emit(self.key_box.currentData() or ""))
        lay.addWidget(self.key_box)
        self.summary = label("", wrap=True)
        lay.addWidget(self.summary)
        self.driving = label("La sessione che stai guidando entra qui quando la termini.", "accent", wrap=True)
        self.driving.hide()
        lay.addWidget(self.driving)
        self.chart_card, cl = card()
        head = QHBoxLayout()
        head.setSpacing(16)
        head.addWidget(label("▬ giro migliore", "accent"))
        head.addWidget(label("▬ giro tipico (mediana)", "muted"))
        head.addStretch(1)
        cl.addLayout(head)
        self.chart = TrendChart()
        cl.addWidget(self.chart)
        lay.addWidget(self.chart_card)
        self.corner_card, dl = card()
        self.corner_title = label("", "kicker")
        dl.addWidget(self.corner_title)
        self.table = table(["Curva", "Prima", "Ora", "Differenza"], (0,))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setMinimumHeight(300)
        dl.addWidget(self.table)
        lay.addWidget(self.corner_card)
        lay.addStretch(1)
        self.set_keys([])

    def set_keys(self, keys: list[str]) -> None:
        from coach_lmu.core.reference import RefKey
        self.key_box.blockSignals(True)
        self.key_box.clear()
        for k in keys:
            self.key_box.addItem(RefKey.from_id(k).as_text(), k)
        self.key_box.blockSignals(False)
        self.key_box.setVisible(bool(keys))
        self.chart_card.setVisible(False)
        self.corner_card.setVisible(False)
        self.summary.setText("Calcolo…" if keys else "Qui vedrai come migliori da una sessione all'altra: serve almeno "
                                                      "un giro valido.")

    def show_progress(self, pr: Progress, driving: bool = False) -> None:
        self.driving.setVisible(driving)
        pts = pr.points
        self.chart_card.setVisible(len(pts) > 1)
        self.corner_card.setVisible(bool(pr.corners))
        if len(pts) < 2:
            self.summary.setText("C'è una sola sessione con questa auto, pista e condizioni: dalla prossima vedrai "
                                 "come cambiano tempi e curve.")
            return
        a, b = pts[0], pts[-1]
        text = (f"Dalla sessione #{a.session_id} ({local_time(a.date)}) alla #{b.session_id} ({local_time(b.date)}): giro migliore "
                f"{signed(b.best - a.best, 3)} s, giro tipico {signed(b.typical - a.typical, 3)} s.")
        if a.spread is not None and b.spread is not None:
            text += f" Variazione tra i giri: da ±{a.spread:.2f} a ±{b.spread:.2f} s.".replace(".", ",").replace(" s,", " s.")
        if a.fuel is not None and b.fuel is not None and abs(a.fuel - b.fuel) > 0.1:
            text += f" Attenzione al peso: carburante {a.fuel:.0%} allora, {b.fuel:.0%} ora."
        self.summary.setText(text)
        self.chart.set_points(pts)
        self.corner_title.setText(f"CURVE · TEMPO TIPICO, SESSIONE #{a.session_id} E #{b.session_id}")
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
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(14)
        head = QHBoxLayout()
        names = QVBoxLayout()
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
        c2, l2 = card(margins=(8, 12, 8, 8))
        k = label("GIRI DELLA SESSIONE SELEZIONATA", "kicker")
        k.setContentsMargins(8, 0, 0, 0)
        l2.addWidget(k)
        self.laps = table(["Giro", "Tempo", "Dal migliore", "Settore 1", "Settore 2", "Settore 3", "Stato"], (6,))
        self.laps.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        l2.addWidget(self.laps)
        lay.addWidget(c2, 2)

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
                          else "Nessuna sessione ancora: avvia il coach e fai qualche giro.")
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
    beep_test_requested = Signal()
    update_check_requested = Signal()
    update_requested = Signal()
    arrange_toggled = Signal(bool)
    reset_requested = Signal()
    folder_requested = Signal()

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(16)
        lay.addWidget(label("Impostazioni", "h1"))

        g = self._section(lay, "VOCE")
        self.voice_mode = ChipChoice([("cues", "Frasi e parole brevi prima delle curve"),
                                      ("straights", "Solo sui rettilinei"), ("off", "Spenta")], "cues", self._voice)
        self._row(g, "Consigli a voce", self.voice_mode)
        self.traffic = ChipChoice([("off", "No"), ("classes", "Classi più veloci in arrivo"),
                                   ("all", "Anche auto affiancate (sperimentale)")], settings.traffic, self._traffic)
        self._row(g, "Traffico", self.traffic)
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

        g = self._section(lay, "SEGNALE DI STACCATA")
        self.beep_volume, self.beep_volume_text = self._slider(0, 100)
        self.beep_test = QPushButton("▶  Prova il beep")
        self.beep_test.clicked.connect(self.beep_test_requested.emit)
        self._row(g, "Volume del beep", self.beep_volume, self.beep_volume_text, self.beep_test)
        self.reaction, self.reaction_text = self._slider(0, 60)
        self._row(g, "Anticipo (tempo di reazione)", self.reaction, self.reaction_text)
        self._row(g, "", label("Il beep e «FRENA» arrivano questo tempo prima del punto di staccata del riferimento.",
                               "muted", wrap=True))

        g = self._section(lay, "HUD IN GIOCO")
        self.element_chips = {}
        box = QWidget()
        bl = QGridLayout(box)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        for i, (key, cls) in enumerate(ELEMENTS.items()):
            b = chip(cls.label, key in settings.elements)
            b.toggled.connect(self._changed)
            self.element_chips[key] = b
            bl.addWidget(b, i // 3, i % 3)
        self._row(g, "Elementi", box)
        self.opacity, self.opacity_text = self._slider(20, 100)
        self._row(g, "Opacità", self.opacity, self.opacity_text)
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

        g = self._section(lay, "AGGIORNAMENTI")
        self.update_btn = QPushButton("Cerca aggiornamenti")
        self.update_btn.clicked.connect(self._update_clicked)
        self.update_note = label(f"Hai la versione {__version__}.", "muted", wrap=True)
        self._row(g, "Nuove versioni", self.update_btn)
        self._row(g, "", self.update_note)
        self.auto_update = chip("Controlla all'avvio", settings.check_updates)
        self.auto_update.clicked.connect(self._auto_update)
        self._row(g, "Automatico", self.auto_update)
        self.update_ready = False

        g = self._section(lay, "DATI")
        folder = QPushButton("Apri la cartella dei dati")
        folder.clicked.connect(self.folder_requested.emit)
        self._row(g, "Solo su questo PC", folder)
        self._row(g, "", label(f"{paths.data_dir()} · versione {__version__}", "muted", wrap=True))
        lay.addStretch(1)
        self.sync()
        self.voice_combo.currentIndexChanged.connect(self._changed)
        for s in (self.reaction, self.opacity, self.scale, self.beep_volume, self.voice_volume):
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
        cl.addWidget(label(title, "kicker"))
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
            grows = isinstance(w, (QSlider, QComboBox, ChipChoice)) or (not text and i == 0)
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

    def sync(self) -> None:
        """Show the settings (they also change from the home page and while driving)."""
        s = self.settings
        self.traffic.set_value(s.traffic)
        self.voice_mode.set_value("off" if not s.voice else ("cues" if s.voice_cues else "straights"))
        pairs = [(self.reaction, round(s.reaction_time_s * 100)), (self.opacity, round(s.opacity * 100)),
                 (self.scale, round(s.scale * 100)), (self.beep_volume, round(s.beep_volume * 100)),
                 (self.voice_volume, round(s.voice_volume * 100))]
        for w, v in pairs:
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        for w, on in [(self.audio_only, s.audio_only)] + [(b, k in s.elements) for k, b in self.element_chips.items()]:
            w.blockSignals(True)
            w.setChecked(on)
            w.blockSignals(False)
        self._texts()

    def _traffic(self, key: str) -> None:
        self.settings.traffic = key
        self.changed.emit()

    def _voice(self, key: str) -> None:
        self.settings.voice = key != "off"
        self.settings.voice_cues = key == "cues"
        self.changed.emit()

    def _arrange(self, on: bool) -> None:
        self.arrange.setText("Fatto: blocca gli elementi" if on else "Sposta gli elementi…")
        self.arrange_toggled.emit(on)

    def _changed(self, *_a) -> None:
        s = self.settings
        s.reaction_time_s = self.reaction.value() / 100
        s.opacity, s.scale = self.opacity.value() / 100, self.scale.value() / 100
        s.beep_volume, s.voice_volume = self.beep_volume.value() / 100, self.voice_volume.value() / 100
        s.audio_only = self.audio_only.isChecked()
        s.voice_name = self.voice_combo.currentData() or ""
        s.elements = [k for k, b in self.element_chips.items() if b.isChecked()]
        self._texts()
        self.changed.emit()
