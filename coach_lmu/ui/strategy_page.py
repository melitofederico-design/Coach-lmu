"""The endurance plan: a few numbers in, stints, drivers and the verdict on lift and coast out."""

from __future__ import annotations

from dataclasses import fields, replace
from pathlib import Path

from PySide6.QtCore import QLocale, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QValidator
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QLineEdit, QPlainTextEdit, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from coach_lmu.coaching import strategy_it as T
from coach_lmu.coaching import team_it as TE
from coach_lmu.core.strategy import Plan, Race, in_the_wet, lico, parse_drivers, plan, rain_plan, team_average, with_lico
from coach_lmu.ui.pages import item, table
from coach_lmu.ui.team_card import TeamCard
from coach_lmu.ui.theme import ACCENT, BG, LINE, MUTED, PANEL2, ROAD, SIDE, TEXT, WARN, px_font
from coach_lmu.ui.widgets import card, chip, label, restyle

#        field           text                                       lo     hi   decimals unit
FIELDS = (("hours", "Durata della gara", 0.2, 48, 1, " ore"),
          ("lap_s", "Tempo sul giro in gara", 20, 900, 1, ""),
          ("fuel_l", "Benzina a giro", 0.1, 30, 2, " l"),
          ("energy_pct", "Energia virtuale a giro (0 = non c'è)", 0, 50, 2, " %"),
          ("tank_l", "Benzina a bordo con il pieno", 5, 200, 1, " l"),
          ("stop_s", "Sosta: tempo perso per passare dai box", 0, 600, 0, " s"),
          ("refuel_s", "Sosta: rifornimento da vuoto a pieno", 0, 600, 0, " s"),
          ("tyre_s", "Sosta: secondi in più se cambi le gomme", 0, 300, 0, " s"),
          ("tyre_every", "Gomme nuove ogni quante soste (0 = mai)", 0, 20, 0, ""),
          ("reserve_laps", "Riserva a ogni sosta", 0, 5, 1, " giri"),
          ("wet_pct", "Quanto è più lento il giro sul bagnato", 0, 60, 0, " %"),
          ("rain_from", "Pioggia prevista dal giro (0 = no)", 0, 1000, 0, ""),
          ("lico_save_pct", "Lico: quanto risparmi a giro", 0, 40, 1, " %"),
          ("lico_cost_s", "Lico: quanto perdi a giro", 0, 10, 2, " s"))
MEASURED = {"lap_s", "fuel_l", "energy_pct", "tank_l", "stop_s", "refuel_s", "tyre_s", "lico_save_pct", "lico_cost_s"}


#: One colour per driver, only to follow a name along the race: the name is always written.
DRIVERS = [QColor(c) for c in ("#2a6b8a", "#5b62a6", "#7d5a85", "#3a7068", "#6f6a3c", "#7a5650")]


class LapTimeBox(QDoubleSpinBox):
    """Minutes and seconds, "1:26,3"; plain seconds can be typed too."""

    def textFromValue(self, v: float) -> str:
        return T.laptime(v)

    def valueFromText(self, text: str) -> float:
        v = T.seconds(text)
        return self.value() if v is None else v

    def validate(self, text: str, pos: int):
        if T.seconds(text) is not None:
            return QValidator.State.Acceptable, text, pos
        ok = all(c in "0123456789:., s" for c in text)
        return QValidator.State.Intermediate if ok else QValidator.State.Invalid, text, pos


class StintChart(QWidget):
    """The race from left to right: who drives, until when, on which lap to stop. One band for each plan."""

    def __init__(self) -> None:
        super().__init__()
        self.race, self.plans = Race(), []
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_plans(self, r: Race, plans: list[tuple[str, Plan]]) -> None:
        """The first is the one to follow, the others are for comparison."""
        self.race, self.plans = r, plans
        self.setFixedHeight(34 + sum(self._height(i) for i in range(len(plans))))
        self.setAccessibleName(". ".join(name for name, _p in plans))
        self.update()

    @staticmethod
    def _height(i: int) -> int:
        return 182 if i == 0 else 108

    def paintEvent(self, _e) -> None:
        if not self.plans:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        total = max(self.race.hours * 3600, *(pl.time_s for _n, pl in self.plans))
        left, wide = 1.0, self.width() - 32.0
        x = lambda s: left + s / total * wide
        step = next((h for h in (0.25, 0.5, 1, 2, 3, 6, 12) if h * 3600 / total * wide >= 76), 24)
        p.setFont(px_font(15))
        for i in range(int(total / 3600 / step + 1e-6) + 1):
            at = x(i * step * 3600)
            p.setPen(QPen(LINE, 1))
            p.drawLine(QPointF(at, 26), QPointF(at, self.height()))
            p.setPen(MUTED)
            side = Qt.AlignmentFlag.AlignLeft if i == 0 else Qt.AlignmentFlag.AlignHCenter
            p.drawText(QRectF(at if i == 0 else at - 38, 2, 76, 20), side, T.clock(i * step * 3600, self.race.start))
        names = list(dict.fromkeys(s.driver for _n, pl in self.plans for s in pl.stints if s.driver))
        y = 34.0
        for i, (name, pl) in enumerate(self.plans):
            self._band(p, x, y, i == 0, name, pl, names)
            y += self._height(i)
        p.end()

    def _band(self, p: QPainter, x, y: float, main: bool, name: str, pl: Plan, names: list[str]) -> None:
        p.setFont(px_font(18, 600))
        width = p.fontMetrics().horizontalAdvance(name)
        p.fillRect(QRectF(0, y, width + 10, 26), BG)                       # the hour lines do not cross the words
        p.setPen(TEXT if main else MUTED)
        p.drawText(QRectF(1, y, self.width(), 26), Qt.AlignmentFlag.AlignVCenter, name)
        y, tall, last = y + 32, 82.0 if main else 56.0, -1e9
        for k, s in enumerate(pl.stints):
            r = QRectF(x(s.begin), y, max(2.0, x(s.end) - x(s.begin)), tall)
            color = QColor(DRIVERS[names.index(s.driver) % len(DRIVERS)] if s.driver else SIDE)
            p.setPen(Qt.PenStyle.NoPen if s.driver else QPen(WARN, 1.5))
            p.setBrush(color if main else color.darker(135))
            p.drawRoundedRect(r, min(6.0, r.width() / 2), 6)
            room = int(r.width() - 16)
            if room >= 24:
                p.setPen(TEXT if s.driver else WARN)
                p.setFont(px_font(20 if main else 16, 600))
                who, laps = s.driver or "nessuno libero", f"{s.laps} giri, fino a {T.clock(s.end, self.race.start)}"
                p.drawText(QRectF(r.x() + 8, y + (14 if main else 6), room, 26), Qt.AlignmentFlag.AlignVCenter,
                           p.fontMetrics().elidedText(who, Qt.TextElideMode.ElideRight, room))
                p.setFont(px_font(15))
                if p.fontMetrics().horizontalAdvance(laps) > room:
                    laps = f"{s.laps} giri"
                if p.fontMetrics().horizontalAdvance(laps) <= room:
                    p.drawText(QRectF(r.x() + 8, y + (42 if main else 30), room, 20), Qt.AlignmentFlag.AlignVCenter, laps)
            if k + 1 < len(pl.stints):
                at = (x(s.end) + x(pl.stints[k + 1].begin)) / 2
                p.fillRect(QRectF(at - 1.5, y - 5, 3, tall + 10), ACCENT)
                if main and at - last >= 66:
                    last = at
                    p.fillRect(QRectF(at - 32, y + tall + 8, 64, 40), BG)
                    p.setPen(TEXT)
                    p.setFont(px_font(15, 600))
                    p.drawText(QRectF(at - 32, y + tall + 8, 64, 20), Qt.AlignmentFlag.AlignCenter, f"Sosta {k + 1}")
                    p.setPen(MUTED)
                    p.setFont(px_font(15))
                    p.drawText(QRectF(at - 32, y + tall + 27, 64, 20), Qt.AlignmentFlag.AlignCenter, f"giro {s.first + s.laps - 1}")


class LoadBars(QWidget):
    """How many laps the fuel and the energy last: the shorter one decides the stint."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[tuple[str, float, str]] = []

    def set_race(self, r: Race) -> None:
        rows = [("Benzina", r.tank_l / r.fuel_l, f"{T.num(r.fuel_l, 2)} l a giro")]
        if r.energy_pct > 0:
            rows.append(("Energia virtuale", 100 / r.energy_pct, f"{T.num(r.energy_pct, 2)}% a giro"))
        self.rows = sorted(rows, key=lambda x: x[1])
        self.setFixedHeight(62 * len(rows))
        self.setAccessibleName(". ".join(f"{n}: {T.num(v)} giri" for n, v, _t in self.rows))
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        for i, (name, laps, each) in enumerate(self.rows):
            y = 62.0 * i
            p.setPen(TEXT)
            p.setFont(px_font(16))
            p.drawText(QRectF(0, y, w, 22), Qt.AlignmentFlag.AlignVCenter, name)
            p.setFont(px_font(16, 600))
            p.drawText(QRectF(0, y, w, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, f"{T.num(laps)} giri")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(PANEL2)
            p.drawRoundedRect(QRectF(0, y + 25, w, 9), 4, 4)
            p.setBrush(ROAD if i else TEXT)
            p.drawRoundedRect(QRectF(0, y + 25, w * laps / self.rows[-1][1], 9), 4, 4)
            p.setPen(MUTED)
            p.setFont(px_font(14))
            p.drawText(QRectF(0, y + 37, w, 18), Qt.AlignmentFlag.AlignVCenter, each)
        p.end()


class StrategyPage(QWidget):
    key_requested = Signal(str)

    def __init__(self, cfg: dict) -> None:
        super().__init__()
        from coach_lmu import strategy
        self.cfg, self.view = cfg, strategy.StrategyView([])
        self.race, self.by_hand = strategy.saved()
        self._filling = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(32, 22, 32, 20)
        lay.setSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(18)
        row.addWidget(label("Strategia", "h1"))
        self.key_box = QComboBox()
        self.key_box.currentIndexChanged.connect(lambda _i: self.key_requested.emit(self.key_box.currentData() or ""))
        self.key_box.hide()
        row.addWidget(self.key_box)
        row.addStretch(1)
        lay.addLayout(row)

        self.team = TeamCard()
        lay.addWidget(self.team)
        self.headline = label("", "big", wrap=True)
        self.verdict = label("", "h2")
        self.why = label("", wrap=True)
        self.warning = label("", "warn", wrap=True)
        for w in (self.headline, self.warning, self.verdict, self.why):
            lay.addWidget(w)
        lay.addSpacing(6)
        self.chart = StintChart()
        lay.addWidget(self.chart)

        self.below = QWidget()
        cols = QHBoxLayout(self.below)
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(14)

        def column(title: str):
            c, cl = card(margins=(20, 14, 20, 16), spacing=8)
            cl.addWidget(label(title, "h2"))
            cols.addWidget(c, 1)
            return cl
        cl = column("Cosa finisce prima")
        self.loads = LoadBars()
        cl.addWidget(self.loads)
        self.limit = label("", "muted", wrap=True)
        cl.addWidget(self.limit)
        cl.addStretch(1)
        cl = column("Se cambia qualcosa")
        self.wet = label("", wrap=True)
        self.rain = label("", wrap=True)
        for w in (self.rain, self.wet, label(T.SAFETY_CAR, wrap=True), label(T.ALSO, "muted", wrap=True)):
            cl.addWidget(w)
        cl.addStretch(1)
        cl = column("Per la squadra")
        self.each_note = label("", wrap=True)
        cl.addWidget(self.each_note)
        self.stop_note = label("", "muted", wrap=True)
        cl.addWidget(self.stop_note)
        cl.addStretch(1)
        self.save_btn = QPushButton("Salva immagine o PDF")
        self.save_btn.setObjectName("primary")
        self.save_btn.clicked.connect(self._save_file)
        self.image_btn = QPushButton("Copia come immagine")
        self.image_btn.clicked.connect(self._copy_image)
        self.copy_btn = QPushButton("Copia come testo")
        self.copy_btn.clicked.connect(self._copy)
        for w in (self.save_btn, self.image_btn, self.copy_btn):
            cl.addWidget(w)
        self.said = label("", "muted", wrap=True)
        cl.addWidget(self.said)
        lay.addWidget(self.below)

        self.edit_btn = QPushButton()
        self.edit_btn.clicked.connect(lambda: self._edit(not self.edit_card.isVisibleTo(self)))
        rr = QHBoxLayout()
        rr.addWidget(self.edit_btn)
        self.source = label("", "muted", wrap=True)
        rr.addWidget(self.source, 1)
        lay.addLayout(rr)

        self.edit_card, cl = card("panel", (20, 16, 20, 18))
        g = QGridLayout()
        g.setHorizontalSpacing(20)
        g.setVerticalSpacing(8)
        self.boxes: dict[str, QDoubleSpinBox] = {}
        half = (len(FIELDS) + 1) // 2
        for i, (key, text, lo, hi, digits, unit) in enumerate(FIELDS):
            b = LapTimeBox() if key == "lap_s" else QDoubleSpinBox()
            b.setLocale(QLocale(QLocale.Language.Italian))
            b.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
            b.setRange(lo, hi)
            b.setDecimals(digits)
            b.setSuffix(unit)
            b.setSingleStep(10 ** -min(digits, 1))
            b.setKeyboardTracking(False)
            b.setMinimumWidth(120)
            b.valueChanged.connect(lambda _v, k=key: self._edited(k))
            self.boxes[key] = b
            r, col = i % half, i // half * 2
            g.addWidget(label(text, "muted", wrap=True), r, col)
            g.addWidget(b, r, col + 1)
        g.setColumnStretch(0, 1)
        g.setColumnStretch(2, 1)
        cl.addLayout(g)
        self.reset_btn = QPushButton("Rimetti i miei dati misurati")
        self.reset_btn.clicked.connect(self._reset)
        rr = QHBoxLayout()
        rr.addWidget(self.reset_btn)
        rr.addStretch(1)
        cl.addLayout(rr)
        cl.addWidget(label("Piloti", "h2"))
        cl.addWidget(label("Uno per riga. Se uno c'è solo in certe ore della gara scrivile accanto, per esempio «Anna 0-3, 5-6».",
                           "muted", wrap=True))
        self.drivers = QPlainTextEdit()
        self.drivers.setFixedHeight(96)
        self.drivers.textChanged.connect(lambda: self._edited("drivers"))
        cl.addWidget(self.drivers)
        cl.addWidget(label("Consumi e tempo sul giro di ogni pilota, come li leggi in LMU. Quello che lasci a 0 vale come sopra.",
                           "muted", wrap=True))
        self.each_grid = QGridLayout()
        self.each_grid.setHorizontalSpacing(12)
        self.each_grid.setVerticalSpacing(8)
        self.each_boxes: dict[str, tuple[QDoubleSpinBox, ...]] = {}
        cl.addLayout(self.each_grid)
        rr = QHBoxLayout()
        self.double = chip("Due stint di fila per pilota")
        self.double.toggled.connect(lambda _on: self._edited("double"))
        self.start = QLineEdit()
        self.start.setPlaceholderText("14:00")
        self.start.setFixedWidth(90)
        self.start.textChanged.connect(lambda _t: self._edited("start"))
        rr.addWidget(self.double)
        rr.addSpacing(16)
        rr.addWidget(label("Ora di partenza (facoltativa)", "muted"))
        rr.addWidget(self.start)
        rr.addStretch(1)
        cl.addLayout(rr)
        lay.addWidget(self.edit_card)

        self.stint_card, sl = card(margins=(12, 14, 12, 12))
        k = label("Stint per stint", "h2")
        k.setContentsMargins(8, 0, 0, 0)
        sl.addWidget(k)
        self.table = table(list(T.COLUMNS), (1,))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        sl.addWidget(self.table)
        self.driven = label("", "muted", wrap=True)
        self.driven.setContentsMargins(8, 0, 0, 0)
        sl.addWidget(self.driven)
        lay.addWidget(self.stint_card)

        c, cl = card(margins=(20, 14, 20, 16))
        cl.addWidget(label("Il tuo lico (lift and coast)", "h2"))
        self.lico_note = label("", wrap=True)
        cl.addWidget(self.lico_note)
        lay.addWidget(c)
        c, cl = card(margins=(20, 14, 20, 16))
        cl.addWidget(label("Gomme da asciutto o Wet", "h2"))
        self.tyres = label("", wrap=True)
        cl.addWidget(self.tyres)
        lay.addWidget(c)
        lay.addStretch(1)
        self._keep = QTimer(self)
        self._keep.setSingleShot(True)
        self._keep.setInterval(400)
        self._keep.timeout.connect(lambda: strategy.save(self.race, self.by_hand))
        self._edit(False)
        self._fill()

    def _edit(self, on: bool) -> None:
        self.edit_card.setVisible(on)
        self.edit_btn.setText("Chiudi i dati della gara" if on else "Modifica i dati della gara")

    # -- data --------------------------------------------------------------------
    def show_view(self, view) -> None:
        from coach_lmu import strategy
        from coach_lmu.core.reference import RefKey
        self.view = view
        self.key_box.blockSignals(True)
        self.key_box.clear()
        for k in view.keys:
            self.key_box.addItem(RefKey.from_id(k).as_text(), k)
        self.key_box.setCurrentIndex(max(0, self.key_box.findData(view.key_id)))
        self.key_box.blockSignals(False)
        self.key_box.setVisible(bool(view.keys))
        if view.measured is not None and self.by_hand != view.key_id:
            self.race = strategy.with_measured(self.race, view.measured, view.stops)
        self._fill()

    def _reset(self) -> None:
        from coach_lmu import strategy
        self.by_hand = ""
        self.race = strategy.with_measured(self.race, self.view.measured, self.view.stops)
        self._keep.start()
        self._fill()

    def _edited(self, key: str) -> None:
        if self._filling:
            return
        if key == "drivers":
            self._fill_each()
        values = {k: b.value() for k, b in self.boxes.items()}
        each = tuple((n, *(b.value() for b in bs)) for n, bs in self.each_boxes.items() if any(b.value() for b in bs))
        self.race = replace(self.race, **values, drivers=self.drivers.toPlainText(), double=self.double.isChecked(),
                            start=self.start.text(), each=each)
        if key in MEASURED:
            self.by_hand = self.view.key_id
        self._keep.start()
        self._show()

    def _fill_each(self) -> None:
        """A row for each driver; what was typed stays with the name."""
        names = list(dict.fromkeys(d.name for d in parse_drivers(self.drivers.toPlainText())))
        if names == list(self.each_boxes):
            return
        old = {n: v for n, *v in self.race.each}
        while self.each_grid.count():
            w = self.each_grid.takeAt(0).widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.each_boxes = {}
        for k, text in enumerate(("Benzina a giro", "Energia a giro", "Tempo sul giro") if names else (), 1):
            self.each_grid.addWidget(label(text, "muted"), 0, k)
        for i, n in enumerate(names, 1):
            self.each_grid.addWidget(label(n), i, 0)
            row = []
            for k, (hi, digits, unit) in enumerate(((30, 2, " l"), (50, 2, " %"), (900, 1, ""))):
                b = LapTimeBox() if k == 2 else QDoubleSpinBox()
                b.setLocale(QLocale(QLocale.Language.Italian))
                b.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
                b.setRange(0, hi)
                b.setDecimals(digits)
                b.setSuffix(unit)
                b.setKeyboardTracking(False)
                b.setMinimumWidth(110)
                b.setAccessibleName(f"{n}: {('benzina a giro', 'energia a giro', 'tempo sul giro')[k]}")
                b.setValue(old[n][k] if n in old else 0.0)
                b.valueChanged.connect(lambda _v: self._edited("each"))
                self.each_grid.addWidget(b, i, k + 1)
                row.append(b)
            self.each_boxes[n] = tuple(row)
        self.each_grid.setColumnStretch(0, 1)

    def _fill(self) -> None:
        self._filling = True
        for f in fields(Race):
            if f.name in self.boxes:
                self.boxes[f.name].setValue(getattr(self.race, f.name))
        self.drivers.setPlainText(self.race.drivers)
        self._fill_each()
        self.double.setChecked(self.race.double)
        self.start.setText(self.race.start)
        self._filling = False
        self._show()

    @property
    def lico_measured(self) -> bool:
        m = self.view.measured
        return m is not None and m.lico is not None and m.lico.cost_s > 0

    def _show(self) -> None:
        r, m = self.race, self.view.measured
        self.said.setText("")
        self.source.setText(T.measure_text(m) + (" Hai cambiato qualche valore a mano." if m and self.by_hand == self.view.key_id else ""))
        self.reset_btn.setVisible(m is not None and self.by_hand == self.view.key_id)
        self.lico_note.setText(T.lico_measured(m))
        self.tyres.setText(T.tyres_text(self.view.tyres))
        self.stop_note.setText(f"{T.stop_kinds(r)} {T.stop_text(r, self.view.stops)}")
        warning = T.stop_warning(r, self.cfg["strategy"]["stop_min_s"])
        self.warning.setText(warning)
        self.warning.setVisible(bool(warning))
        self.plan = p = plan(r)
        for w in (self.stint_card, self.verdict, self.why, self.chart, self.below):
            w.setVisible(p is not None)
        if p is None:
            self.headline.setText("Con questi consumi un pieno non basta per un giro: controlla i dati della gara.")
            self.wet.setText("")
            self.rain.setText("")
            self._edit(True)
            return
        mean = team_average(r, p)
        self.each_note.setText(TE.each_text(r, p))
        self.each_note.setVisible(bool(r.each))
        self.advice = lico(mean, plan(mean) or p, self.cfg["strategy"]["min_gain_s"])
        verdict, why = T.lico_text(mean, self.advice, self.lico_measured)
        if r.each:
            why += " Sono valori medi della squadra."
        self.headline.setText(T.band("Il piano", p).split(": ", 1)[1] if r.each else T.title(p, self.advice))
        self.limit.setText(f"{T.limit_text(mean)} " + ("Consumo medio della squadra." if r.each else T.stint_text(r)))
        self.loads.set_race(mean)
        saving = None if r.each else with_lico(r, self.advice)
        plain = T.band("Senza lico" if saving else "Il piano", p)
        self.chart.set_plans(r, [(T.band("Con il lico", saving), saving), (plain, p)] if saving else [(plain, p)])
        restyle(self.verdict, "midgain" if self.advice.kind == "yes" else "h2")
        self.verdict.setText(verdict)
        self.why.setText(why)
        self.rain.setText(self._rain())
        self.wet.setText(T.wet_text(p, plan(in_the_wet(r)), r))
        rows = T.rows(r, p)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for k, v in enumerate(row):
                self.table.setItem(i, k, item(v, False))
        self.table.setFixedHeight(min(len(rows), 12) * 36 + 40)
        self.driven.setText("Tempo di guida: " + ", ".join(f"{n} {T.clock(t)}" for n, t in p.driven().items()))

    def _rain(self) -> str:
        return T.rain_text(self.race, rain_plan(self.race, self.plan, self.cfg["rain"]["unknown_tyre_s"]))

    # -- for the team --------------------------------------------------------------
    def text(self) -> str:
        return T.shared(self.key_box.currentText(), self.race, self.plan, plan(in_the_wet(self.race)), self.advice, self.lico_measured,
                        self._rain() if self.race.rain_from >= 1 else "")

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.text())
        self.said.setText("Copiato: incollalo nella chat.")

    def sheet(self) -> QImage:
        """The plan for the whole team, drivers included."""
        from coach_lmu.ui.plan_sheet import PlanSheet
        s = PlanSheet(self.key_box.currentText(), self.race, self.plan, self._rain() if self.race.rain_from >= 1 else "")
        try:
            return s.image()
        finally:
            s.deleteLater()

    def _copy_image(self) -> None:
        QApplication.clipboard().setImage(self.sheet())
        self.said.setText("Copiata: incollala nella chat.")

    def _save_file(self) -> None:
        from coach_lmu.ui import plan_sheet
        kinds = {"Immagine (*.png)": ".png", "PDF (*.pdf)": ".pdf", "Testo (*.txt)": ".txt"}
        path, kind = QFileDialog.getSaveFileName(self, "Salva il piano", "piano-gara.png", ";;".join(kinds))
        if not path:
            return
        if Path(path).suffix.lower() not in kinds.values():
            path += kinds.get(kind, ".png")
        try:
            if path.lower().endswith(".txt"):
                Path(path).write_text(self.text(), encoding="utf-8")
            else:
                plan_sheet.save(self.sheet(), path)
            self.said.setText(f"Salvato: {Path(path).name}")
        except OSError as exc:
            self.said.setText(f"Non sono riuscito a salvarlo: {exc.strerror or exc}.")
