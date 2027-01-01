"""The page «In pista»: what to choose on the left, the track in the middle, the boxes of the HUD on the right (ADR-0041).

The same page serves before and during the drive: only the middle changes.
"""

from __future__ import annotations

from types import SimpleNamespace

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QPushButton, QSizePolicy, QSlider, QStackedLayout, QVBoxLayout, QWidget

from coach_lmu.coaching import messages_it as M
from coach_lmu.coaching import pitwall_it
from coach_lmu.coaching.live_coach import LiveAdvice, target_met
from coach_lmu.coaching.session_plan import Coaching
from coach_lmu.core.analysis import KeyAnalysis
from coach_lmu.ui.charts import EmptyCard, HeroMap, LapBars, RoadMap, fmt_lap, signed
from coach_lmu.ui.overlay import ELEMENTS, FULLSCREEN_NOTE, PROFILES, LapsElement, OverlaySettings, fmt_delta, lap_text
from coach_lmu.ui.pages import key_text, scrolled, without_name
from coach_lmu.ui.theme import ACCENT, KERB, LINE, PANEL2, SIDE, TEXT
from coach_lmu.ui.widgets import ChipChoice, ManyChoice, Switch, card, chip, clear, label, restyle

SIDE_W = 292
INNER_W = SIDE_W - 32
HUD_NAMES = {"count": "Conto alla rovescia", "race": "Distacchi", "wall": "Muretto, solo in gara"}      # short: one line each


def side_column() -> tuple[QWidget, QVBoxLayout]:
    """A panel of fixed width that scrolls by itself when the window is low."""
    f, lay = card("card", (16, 14, 16, 14), 7)
    f.setFixedWidth(SIDE_W)
    s = scrolled(f)
    f.setObjectName("card")                                  # ``scrolled`` names it after the page
    s.setFixedWidth(SIDE_W + 12)
    s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return s, lay


# --------------------------------------------------------------------------- left: what to choose


class Controls(QWidget):
    """Start, who to follow, what to work on, what to hear. Everything can change while the coach is running."""

    changed = Signal()
    reference_changed = Signal()
    sample_requested = Signal(str)                   # "brake" | "voice": hear the new volume

    SWITCHES = (("voice", "Voce del coach"), ("voice_sentences", "Consigli in rettilineo"), ("voice_cues", "Parole prima della curva"),
                ("voice_after", "Esito dopo la curva"), ("beep_brake", "Beep della frenata"), ("beep_gas", "Beep del gas"))

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        box, lay = side_column()
        outer.addWidget(box)
        self.start_btn = QPushButton("▶  Avvia il coach")
        self.stop_btn = QPushButton("■  Ferma e analizza")
        for b in (self.start_btn, self.stop_btn):
            b.setObjectName("primary")
            lay.addWidget(b)
        self.stop_btn.hide()
        self.auto = self._switch(lay, "auto_start", "Parte da solo in pista")
        self.auto.setToolTip("Parte quando esci dai box e si ferma quando torni: Coach LMU deve restare aperto.")
        self.reference = ChipChoice([("fastest", "Il più veloce"), ("self", "Me stesso")], settings.reference, self._reference)
        self.reference.setToolTip("Il più veloce tra i piloti con la tua auto, oppure solo i tuoi giri.")
        self._group(lay, "Chi vuoi seguire", self.reference)
        self.focus = ManyChoice(list(M.FOCUS_LABELS.items()), settings.focus, lambda k: self._set("focus", k), width=INNER_W)
        self._group(lay, "Su cosa lavori", self.focus)
        self.corners = ChipChoice([("1", "1"), ("3", "3"), ("5", "5")], "3", lambda k: self._set("voice_corners", int(k)))
        self._group(lay, "Curve insieme", self.corners)
        lay.addSpacing(6)
        lay.addWidget(label("Cosa vuoi sentire", "kicker"))
        self.switches = {k: self._switch(lay, k, text) for k, text in self.SWITCHES}
        self.beep_volume, self.beep_text = self._volume(lay, "Beep", "beep_volume", "brake")
        self.voice_volume, self.voice_text = self._volume(lay, "Voce", "voice_volume", "voice")
        lay.addSpacing(4)
        self.audio_only = self._switch(lay, "audio_only", "Solo audio, per la VR")
        lay.addStretch(1)
        self.diag_btn = QPushButton("Verifica il collegamento")
        self.diag_btn.setToolTip("Controlla per 15 secondi se Coach LMU riceve i dati dal gioco.")
        lay.addWidget(self.diag_btn)
        self.sync()

    @staticmethod
    def _group(lay, title: str, w: QWidget) -> None:
        lay.addSpacing(6)
        lay.addWidget(label(title, "kicker"))
        lay.addWidget(w)

    def _switch(self, lay, key: str, text: str) -> Switch:
        b = Switch(text, getattr(self.settings, key))
        b.clicked.connect(lambda on, k=key: self._set(k, on))
        lay.addWidget(b)
        return b

    def _volume(self, lay, text: str, key: str, sample: str):
        s, t = QSlider(Qt.Orientation.Horizontal), label("", "strong")
        s.setRange(0, 100)
        s.setAccessibleName(f"Volume: {text}")
        t.setFixedWidth(46)
        t.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        name = label(text)
        name.setFixedWidth(44)
        row = QHBoxLayout()
        row.setSpacing(4)
        for w, k in ((name, 0), (s, 1), (t, 0)):
            row.addWidget(w, k)
        lay.addLayout(row)
        s.valueChanged.connect(lambda v: self._set(key, v / 100))
        s.sliderReleased.connect(lambda: self.sample_requested.emit(sample))
        return s, t

    def _set(self, key: str, value) -> None:
        setattr(self.settings, key, value)
        self.sync()
        self.changed.emit()

    def _reference(self, key: str) -> None:
        self._set("reference", key)
        self.reference_changed.emit()

    def set_live(self, on: bool) -> None:
        self.start_btn.setVisible(not on)
        self.stop_btn.setVisible(on)

    def sync(self) -> None:
        s = self.settings
        self.auto.setChecked(s.auto_start)
        self.audio_only.setChecked(s.audio_only)
        self.reference.set_value(s.reference)
        self.focus.set_value(s.focus)
        self.corners.set_value(str(s.voice_corners))
        for k, b in self.switches.items():
            b.setChecked(getattr(s, k))
            b.setEnabled(s.voice or not k.startswith("voice_"))
        for w, t, v in ((self.beep_volume, self.beep_text, s.beep_volume), (self.voice_volume, self.voice_text, s.voice_volume)):
            w.blockSignals(True)
            w.setValue(round(v * 100))
            w.blockSignals(False)
            t.setText(f"{w.value()}%" if w.value() else "muto")


# --------------------------------------------------------------------------- right: the HUD


class HudPreview(QWidget):
    """The screen of the game in small, with every box where it really is."""

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        self.setAccessibleName("Dove sono i riquadri sullo schermo")
        g = QGuiApplication.primaryScreen().geometry()
        self.setFixedHeight(round(min(INNER_W * g.height() / max(g.width(), 1), 190)))

    def boxes(self) -> dict[str, QRectF]:
        """Element -> its place, as fractions of the main screen; the ones on another monitor are left out."""
        g, out = QGuiApplication.primaryScreen().geometry(), {}
        for key, cls in ELEMENTS.items():
            if not self.settings.shows(key):
                continue
            w, h = cls.base[0] * self.settings.scale, cls.base[1] * self.settings.scale
            pos = cls.place(self.settings, int(w), int(h))
            r = QRectF((pos.x() - g.x()) / g.width(), (pos.y() - g.y()) / g.height(), w / g.width(), h / g.height())
            if r.intersects(QRectF(0, 0, 1, 1)):
                out[key] = r
        return out

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(LINE, 1))
        p.setBrush(SIDE)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 5, 5)
        p.setPen(QPen(PANEL2, 2))
        sky = h * 0.44
        p.drawLine(QPointF(2, sky), QPointF(w - 2, sky))
        for x in (w * 0.05, w * 0.95):
            p.drawLine(QPointF(x, h - 2), QPointF(w / 2 + (x - w / 2) * 0.06, sky))
        if not self.settings.audio_only:
            p.setPen(QPen(ACCENT, 1.5))
            p.setBrush(PANEL2)
            p.setClipRect(QRectF(1, 1, w - 2, h - 2))
            for r in self.boxes().values():
                p.drawRoundedRect(QRectF(r.x() * w, r.y() * h, r.width() * w, r.height() * h).adjusted(1, 1, -1, -1), 2, 2)
        p.end()


class HudBoxes(QWidget):
    """Which boxes the driver sees, for each profile, and where they are."""

    changed = Signal()
    arrange_toggled = Signal(bool)
    look_requested = Signal()

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        box, lay = side_column()
        outer.addWidget(box)
        lay.addWidget(label("HUD in gioco", "h2"))
        self.profile = ChipChoice(list(PROFILES.items()), settings.profile, self._profile)
        self.profile.setToolTip("Ogni profilo ricorda i suoi riquadri, le posizioni e l'opacità.")
        lay.addWidget(self.profile)
        self.preview = HudPreview(settings)
        lay.addWidget(self.preview)
        lay.addSpacing(2)
        self.switches: dict[str, Switch] = {}
        for key, cls in ELEMENTS.items():
            b = Switch(HUD_NAMES.get(key, cls.label), settings.shows(key))
            b.setToolTip(cls.label)
            b.clicked.connect(lambda on, k=key: self._toggled(k, on))
            self.switches[key] = b
            lay.addWidget(b)
        lay.addStretch(1)
        self.arrange = chip("Sposta i riquadri")
        self.arrange.toggled.connect(self._arrange)
        lay.addWidget(self.arrange)
        look = QPushButton("Opacità e dimensione")
        look.clicked.connect(self.look_requested.emit)
        lay.addWidget(look)
        self.sync()

    def _toggled(self, key: str, on: bool) -> None:
        self.settings.show(key, on)
        self.sync()
        self.changed.emit()

    def _profile(self, key: str) -> None:
        self.settings.use_profile(key)
        self.sync()
        self.changed.emit()

    def _arrange(self, on: bool) -> None:
        self.arrange.setText("Fatto: blocca i riquadri" if on else "Sposta i riquadri")
        self.arrange_toggled.emit(on)

    def sync(self) -> None:
        self.profile.set_value(self.settings.profile)
        for k, b in self.switches.items():
            b.setChecked(self.settings.shows(k))
            b.setEnabled(not self.settings.audio_only)       # no HUD at all
        self.arrange.setEnabled(not self.settings.audio_only)
        self.preview.update()


# --------------------------------------------------------------------------- middle, before driving


class LastSession(QWidget):
    """The track with the time lost on it, the corners to work on and the laps of the last session."""

    corner_opened = Signal(int)

    STEPS = ["Avvia LMU ed entra in pista con la tua auto.",
             "Esci dai box e fai 4 giri di riscaldamento.",
             "Il primo giro valido diventa il tuo riferimento e qui compare la pista."]

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        head = QHBoxLayout()
        names = QVBoxLayout()
        names.setSpacing(0)
        self.title = label("Benvenuto", "h1", wrap=True)
        self.subtitle = label("Coach LMU impara dai tuoi giri migliori e ti dice curva per curva dove perdi tempo.", "muted", wrap=True)
        names.addWidget(self.title)
        names.addWidget(self.subtitle)
        names.addStretch(1)
        head.addLayout(names, 1)
        self.times = QWidget()
        tl = QVBoxLayout(self.times)
        tl.setContentsMargins(0, 0, 0, 0)
        tl.setSpacing(0)
        self.ref_time, self.ref_title = label("–", "big"), label("", "muted")
        for w in (self.ref_time, self.ref_title):
            w.setAlignment(Qt.AlignmentFlag.AlignRight)
            tl.addWidget(w)
        self.times.hide()
        head.addWidget(self.times, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)

        self.ref_note = label("", "muted", wrap=True)
        self.ref_note.hide()
        lay.addWidget(self.ref_note)
        self.margin_row = QWidget()
        row = QHBoxLayout(self.margin_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.margin, self.margin_note, self.ideal_time = label("", "gain"), label(""), label("", "muted")
        for w in (self.margin, self.margin_note):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(self.ideal_time)
        self.margin_row.hide()
        lay.addWidget(self.margin_row)

        self.map = HeroMap()
        self.map.corner_clicked.connect(self.corner_opened.emit)
        self.map.setToolTip("Rosso: perdi. Verde: guadagni. Più è largo, più conta. Clicca una curva per vederla in «Analisi».")
        self.steps = EmptyCard("Per cominciare", self.STEPS)
        over = QWidget()
        stack = QStackedLayout(over)
        stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
        for w in (self.steps, self.map):
            stack.addWidget(w)
        lay.addWidget(over, 1)

        self.plan_card = QWidget()
        pl = QVBoxLayout(self.plan_card)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(8)
        pl.addWidget(label("Dove perdi più tempo", "h2"))
        self.plan_note = label("", "muted", wrap=True)
        pl.addWidget(self.plan_note)
        self.improved = label("", "gain", wrap=True)
        pl.addWidget(self.improved)
        self.plan_row = QVBoxLayout()
        self.plan_row.setSpacing(6)
        pl.addLayout(self.plan_row)
        self.plan_card.hide()
        lay.addWidget(self.plan_card)
        self.laps_note = label("", "kicker")
        self.laps_note.hide()
        lay.addWidget(self.laps_note)
        self.bars = LapBars()
        self.bars.setFixedHeight(112)
        self.bars.hide()
        lay.addWidget(self.bars)

    def show_session(self, ka: KeyAnalysis, co: Coaching) -> None:
        self.title.setText(ka.key.track)
        self.subtitle.setText(key_text(ka))
        ref = ka.reference
        self.ref_time.setText(fmt_lap(ref.lap_time) if ref else "–")
        self.ref_title.setText("il più veloce" if ka.rival else "il tuo riferimento")
        alone = ("" if self.settings.reference == "self" else
                 f"{fmt_lap(ka.lighter.lap_time)} di un altro pilota escluso: era più scarico di te" if ka.lighter else
                 "con la tua auto non ho ancora visto nessuno più veloce")
        notes = ([f"Il tuo migliore: {fmt_lap(ka.own_best.lap_time)}", ka.reference_source.rpartition(" · ")[2]] if ref and ka.rival
                 else [f"Riferimento: {ka.reference_source}"] if ref else [])
        if ka.own_lighter is not None:
            notes.append(f"il tuo {fmt_lap(ka.own_lighter.lap_time)} era più da scarico di ora")
        if alone and (not ka.rival or ka.lighter):
            notes.append(alone)
        text = ". ".join(n[:1].upper() + n[1:] for n in notes if n)
        self.ref_note.setText(text + "." if text else "")
        goal = None if ref is None else ref.lap_time if ka.rival else ka.ideal.time if ka.ideal else None
        self.margin.setText(f"{signed(goal - ka.own_best.lap_time, 3)} s" if goal is not None else "")
        self.margin_note.setText("dal più veloce" if ka.rival else "con i tuoi tratti migliori")
        self.ideal_time.setText(f"giro ideale {fmt_lap(ka.ideal.time)}" if ka.ideal else "")
        there = ref is not None
        for w, on in ((self.times, there), (self.ref_note, there and bool(text)), (self.margin_row, goal is not None),
                      (self.steps, not there), (self.plan_card, True), (self.bars, True), (self.laps_note, True)):
            w.setVisible(on)
        self.map.set_data(ka, {s.corner.number: s.loss_vs_ref for s in ka.corner_summaries if s.loss_vs_ref is not None})
        clear(self.plan_row)
        for it in co.plan:
            self.plan_row.addWidget(self._corner(it))
        self.plan_note.setText("" if co.plan else co.note or "Nessuna curva dove perdi tempo rispetto al riferimento.")
        self.plan_note.setVisible(not co.plan)
        self.improved.setVisible(bool(co.reinforcements))
        self.improved.setText("\n".join(f"✓ {r.text}" for r in co.reinforcements))
        self.bars.set_laps([(str(lap.raw.lap_number), lap.lap_time, lap.valid, lap.is_reference) for lap in ka.laps])
        self.laps_note.setText(f"Ultima uscita: {len(ka.laps)} giri, {ka.n_valid_session} validi")

    def _corner(self, it) -> QWidget:
        f, fl = card("card", (14, 7, 10, 7))
        r = QHBoxLayout()
        r.setSpacing(12)
        name, loss = label(it.name, "strong"), label(f"{signed(it.loss_s)} s", "loss")
        name.setMinimumWidth(64)
        loss.setMinimumWidth(60)
        r.addWidget(name)
        r.addWidget(loss)
        r.addWidget(label(without_name(it.advice.text, it.name) if it.advice is not None else "Guarda la curva in «Analisi».",
                          wrap=True), 1)
        b = QPushButton("Perché?")
        b.setToolTip(f"Esercizio: {it.exercise}")
        b.setAccessibleName(f"Perché perdi in {it.name}")
        b.clicked.connect(lambda _=False, n=it.corner: self.corner_opened.emit(n))
        r.addWidget(b)
        fl.addLayout(r)
        return f


# --------------------------------------------------------------------------- middle, while driving


class CarMap(RoadMap):
    """The reference on the road, the corner being worked on and the car. Only the car moves: the rest is drawn once."""

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(190)
        self.selected, self.car = -1, None
        self._drawn: tuple[tuple, QPixmap] | None = None

    def set_reference(self, ref) -> None:
        self.ka = None if ref is None else SimpleNamespace(
            reference=ref, corners=[SimpleNamespace(number=c.number, apex_d=c.apex) for c in ref.corners])
        self._drawn = None
        self.update()

    def show_car(self, d: float | None, selected: int) -> None:
        if (d, selected) != (self.car, self.selected):
            self.car, self.selected = d, selected
            self.update()

    def paintEvent(self, _e) -> None:
        if self.ka is None:
            return
        k = self.devicePixelRatioF()
        key = (id(self.ka), self.width(), self.height(), k, self.selected)
        if self._drawn is None or self._drawn[0] != key:
            pm = QPixmap(round(self.width() * k), round(self.height() * k))
            pm.setDevicePixelRatio(k)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._draw_road(p)
            self._draw_start(p)
            self._draw_numbers(p, {self.selected})
            self._draw_selected(p, self.selected)
            p.end()
            self._drawn = (key, pm)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.drawPixmap(0, 0, self._drawn[1])
        if self.car is not None:
            p.setPen(QPen(KERB, 2))
            p.setBrush(TEXT)
            p.drawEllipse(self._at(self.car), 8, 8)
        p.end()


class LiveView(QWidget):
    """The middle while the coach is running; the same face to the controller as ``LivePanel``."""

    lock_changed = Signal(bool)
    settings_changed = Signal()
    stop_requested = Signal()

    EVERY_MS = 100                                   # apart from the HUD, which follows every sample

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.settings = settings
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        head = QHBoxLayout()
        names = QVBoxLayout()
        names.setSpacing(0)
        self.title = label("Coach acceso", "h1")
        self.status = label("", "muted", wrap=True)
        names.addWidget(self.title)
        names.addWidget(self.status)
        head.addLayout(names, 1)
        right = QVBoxLayout()
        right.setSpacing(0)
        self.delta = label("–", "big")
        self.delta.setFixedWidth(130)                        # its text changes all the time: it must not move the page
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for w in (self.delta, label("dal riferimento", "muted")):
            w.setAlignment(Qt.AlignmentFlag.AlignRight)
            right.addWidget(w)
        head.addLayout(right)
        lay.addLayout(head)
        self.reference = label("", "muted", wrap=True)
        lay.addWidget(self.reference)
        self.map = CarMap()
        lay.addWidget(self.map, 1)

        self.work_card, wl = card("advice", (16, 10, 16, 12), 3)
        self.work_title, self.work, self.work_past = label("", "kicker"), label("", "mid", wrap=True), label("", "muted", wrap=True)
        for w in (self.work_title, self.work, self.work_past):
            wl.addWidget(w)
        lay.addWidget(self.work_card)
        self.progress = label("", "strong", wrap=True)
        lay.addWidget(self.progress)
        self.wall_card, wl = card("advice", (16, 10, 16, 12), 3)
        self.wall = label("", wrap=True)
        wl.addWidget(self.wall)
        lay.addWidget(self.wall_card)

        row = QHBoxLayout()
        row.setSpacing(10)
        f, fl = card("card", (14, 10, 14, 12), 4)
        self.tyre_title = label("Gomme", "kicker")
        fl.addWidget(self.tyre_title)
        g = QGridLayout()
        self.tyres = [label("–", "mid") for _ in range(4)]
        for i, w in enumerate(self.tyres):
            g.addWidget(w, i // 2, i % 2)
        fl.addLayout(g)
        row.addWidget(f, 3)
        f, fl = card("card", (14, 10, 14, 12), 4)
        fl.addWidget(label("Autonomia", "kicker"))
        self.range, self.range_note = label("–", "mid"), label("", "muted", wrap=True)
        fl.addWidget(self.range)
        fl.addWidget(self.range_note)
        fl.addStretch(1)
        row.addWidget(f, 3)
        f, fl = card("card", (14, 10, 14, 12), 3)
        fl.addWidget(label("Ultimi giri", "kicker"))
        self.laps = [(label("", "strong"), label("", "muted")) for _ in range(3)]
        for time, note in self.laps:
            r = QHBoxLayout()
            r.addWidget(time)
            r.addStretch(1)
            r.addWidget(note)
            fl.addLayout(r)
        fl.addStretch(1)
        row.addWidget(f, 4)
        lay.addLayout(row)
        self.voice_label, self.latency = label("", "kicker", wrap=True), label("", "kicker", wrap=True)
        lay.addWidget(self.voice_label)
        lay.addWidget(self.latency)
        self.hint = label(FULLSCREEN_NOTE, "warn", wrap=True)
        lay.addWidget(self.hint)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self.begin("")

    # -- the controller ----------------------------------------------------------
    def begin(self, voice_status: str) -> None:
        self._state = self._tyres = self._race = self._shown = None
        self._advice: dict[int, LiveAdvice] = {}
        self._names: dict[str, int] = {}
        self._working = -1
        self._past: dict[int, list[str]] = {}        # corner -> how the last passages went, newest first
        self.title.setText("Coach acceso")
        self.status.setText("In attesa di LMU…")
        self.reference.setText("Riferimento: in attesa")
        self.voice_label.setText(f"Voce: {voice_status}" if self.settings.voice else "Voce spenta")
        for w in (self.progress, self.latency, self.range_note):
            w.setText("")
        self.delta.setText("–")
        self.range.setText("–")
        self.tyre_title.setText("Gomme")
        for w in self.tyres:
            w.setText("–")
            restyle(w, "mid")
        for i, (time, note) in enumerate(self.laps):
            time.setText("dal primo completo" if i == 0 else "")
            note.setText("")
        self.hint.show()
        self.map.set_reference(None)
        self.map.show_car(None, -1)
        self.set_wall(None)
        self._show_work()
        self._timer.start(self.EVERY_MS)

    def end(self) -> None:
        self._timer.stop()

    def set_wall(self, call) -> None:
        text = pitwall_it.panel(call)
        self.wall.setText(text)
        self.wall_card.setVisible(bool(text))

    def show_live(self, u) -> None:
        """Called at every sample: it only takes note, ``refresh`` draws."""
        if u.state is not None:
            self._state = u.state
        if u.tyres is not None:
            self._tyres = u.tyres
        if u.race is not None:
            self._race = u.race
        if u.live_ref is not None:
            self.map.set_reference(u.live_ref)
            self._names = {c.name: c.number for c in u.live_ref.corners}
        if u.advice is not None:
            new = {a.corner: a for a in u.advice}
            self._past = {n: p for n, p in self._past.items()
                          if n in new and n in self._advice and new[n].kind is self._advice[n].kind}
            self._advice = new
            if self._working not in new:
                self._working = next(iter(new), -1)
            self._show_work()
        for r in u.results:
            a = self._advice.get(r.corner)
            if a is not None:
                self._past[r.corner] = [self._outcome(a, r), *self._past.get(r.corner, [])][:3]
                self._show_work()

    @staticmethod
    def _outcome(a: LiveAdvice, r) -> str:
        if target_met(a, r):
            return "centrato"
        text = M.after_corner(a.kind, r.name, a.target, r.brake_point, r.brake_diff_m, r.brake_peak, r.vmin_kmh, r.throttle_on, 0.5)
        return "quasi" if text is None else text.removeprefix(f"{r.name}: ").rstrip(".")

    def _show_work(self) -> None:
        a = self._advice.get(self._working)
        self.work_card.setVisible(a is not None)
        if a is None:
            return
        self.work_title.setText(f"Stai lavorando su {a.name}")
        self.work.setText(without_name(a.short, a.name).rstrip("."))
        past = self._past.get(a.corner, [])
        self.work_past.setText("Ultimi passaggi, dal più recente: " + "; ".join(past) + "." if past else "Ancora nessun passaggio da confrontare.")

    def refresh(self) -> None:
        if not self.isVisible() or self.window().isMinimized():
            return
        for w in (self.progress, self.latency):              # empty they would leave a hole
            w.setVisible(bool(w.text()))
        st = self._state
        if st is not None:
            n = self._names.get(st.next_corner, -1)
            if n in self._advice and n != self._working:     # the next one being worked on, until another comes
                self._working = n
                self._show_work()
            self.title.setText(f"Giro {st.lap}" if st.lap > 0 else "Giro di uscita")
            self.delta.setText(fmt_delta(st.delta))
            restyle(self.delta, "big" if st.delta is None else "bigloss" if st.delta > 0 else "biggain")
            self.map.show_car(st.d, self._working)
            self.hint.hide()                                 # the driver is on track: the HUD has been seen or not
            for (time, note), r in zip(self.laps, st.laps):
                text, _color = LapsElement.note(r, st.best_lap)
                time.setText(lap_text(r.time_s))
                note.setText(text)
        now = (self._tyres, self._race)
        if now == self._shown:
            return
        self._shown = now
        if self._tyres:
            best = self._tyres[0].optimal_c
            self.tyre_title.setText("Gomme" if best is None else f"Ottimale {best}°")
            for w, t in zip(self.tyres, self._tyres):
                w.setText(f"{t.temp_c}°")
                restyle(w, "mid" if t.optimal_c is None else {-1: "midref", 0: "midgain", 1: "midloss"}[t.level])
        if self._race is not None:
            s = self._race.limit
            energy = s is self._race.energy
            self.range.setText("–" if s.laps is None else f"{s.laps:.1f} giri".replace(".", ","))
            left = f"{s.left:.0f}%" if energy else f"{s.left:.0f} l"
            self.range_note.setText(f"{'Energia' if energy else 'Benzina'}: {left}")


# --------------------------------------------------------------------------- the page


class HomePage(QWidget):
    lost_accepted = Signal()
    lost_ignored = Signal()
    start_requested = Signal()
    diagnose_requested = Signal()
    corner_opened = Signal(int)
    settings_changed = Signal()
    reference_changed = Signal()
    arrange_toggled = Signal(bool)
    look_requested = Signal()
    sample_requested = Signal(str)

    def __init__(self, settings: OverlaySettings) -> None:
        super().__init__()
        self.setObjectName("page")
        self.settings = settings
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 16, 6, 8)
        row.setSpacing(8)
        self.controls, self.hud = Controls(settings), HudBoxes(settings)
        middle = QWidget()
        lay = QVBoxLayout(middle)
        lay.setContentsMargins(4, 0, 8, 0)
        lay.setSpacing(12)
        self.lost_card, bl = card()
        self.lost_note = label("", wrap=True)
        bl.addWidget(self.lost_note)
        br = QHBoxLayout()
        self.lost_add, self.lost_skip = QPushButton("Aggiungi alle sessioni"), QPushButton("Non chiedermelo più")
        self.lost_add.clicked.connect(self.lost_accepted.emit)
        self.lost_skip.clicked.connect(self.lost_ignored.emit)
        for b in (self.lost_add, self.lost_skip):
            br.addWidget(b)
        br.addStretch(1)
        bl.addLayout(br)
        self.lost_card.hide()
        lay.addWidget(self.lost_card)
        self.last, self.live = LastSession(settings), LiveView(settings)
        self.live.end()
        self.live.hide()
        lay.addWidget(self.last, 1)
        lay.addWidget(self.live, 1)
        self.scroll = scrolled(middle)
        row.addWidget(self.controls)
        row.addWidget(self.scroll, 1)
        row.addWidget(self.hud)

        self.start_btn, self.diag_btn = self.controls.start_btn, self.controls.diag_btn
        self.start_btn.clicked.connect(self.start_requested.emit)
        self.controls.stop_btn.clicked.connect(self.live.stop_requested.emit)
        self.diag_btn.clicked.connect(self.diagnose_requested.emit)
        self.last.corner_opened.connect(self.corner_opened.emit)
        self.controls.changed.connect(self.settings_changed.emit)
        self.controls.reference_changed.connect(self.reference_changed.emit)
        self.controls.sample_requested.connect(self.sample_requested.emit)
        self.hud.changed.connect(self.settings_changed.emit)
        self.hud.arrange_toggled.connect(self.arrange_toggled.emit)
        self.hud.look_requested.connect(self.look_requested.emit)

    def show_lost(self, lost: list) -> None:
        rows = [f"{x.when:%d/%m %H:%M} · {x.track} · {x.laps} {'giro' if x.laps == 1 else 'giri'}" for x in lost]
        self.lost_note.setText("Ho trovato uscite con giri che mancano dalle tue sessioni o dai progressi:\n" + "\n".join(rows))
        self.lost_card.setVisible(bool(lost))

    def set_live(self, on: bool) -> None:
        self.hud.arrange.setChecked(False)
        self.live.setVisible(on)
        self.last.setVisible(not on)
        self.controls.set_live(on)
        if not on:
            self.live.end()

    def show_session(self, ka: KeyAnalysis, co: Coaching) -> None:
        self.last.show_session(ka, co)

    def sync(self) -> None:
        self.controls.sync()
        self.hud.sync()
