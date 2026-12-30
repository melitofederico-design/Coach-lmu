"""The endurance plan: a few numbers in, stints, drivers and the verdict on lift and coast out."""

from __future__ import annotations

from dataclasses import fields, replace

from PySide6.QtCore import QLocale, QTimer, Signal
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QGridLayout, QHBoxLayout,
                               QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from coach_lmu.coaching import strategy_it as T
from coach_lmu.core.strategy import Race, in_the_wet, lico, plan
from coach_lmu.ui.pages import item, table
from coach_lmu.ui.widgets import card, chip, label

#        field           text                                       lo     hi   decimals unit
FIELDS = (("hours", "Durata della gara", 0.2, 48, 1, " ore"),
          ("lap_s", "Tempo sul giro in gara", 20, 900, 1, " s"),
          ("fuel_l", "Benzina a giro", 0.1, 30, 2, " l"),
          ("energy_pct", "Energia virtuale a giro (0 = non c'è)", 0, 50, 2, " %"),
          ("tank_l", "Benzina a bordo con il pieno", 5, 200, 1, " l"),
          ("stop_s", "Tempo perso per una sosta, senza rifornire", 0, 600, 0, " s"),
          ("refuel_s", "Tempo per rifornire da vuoto a pieno", 0, 600, 0, " s"),
          ("reserve_laps", "Riserva a ogni sosta", 0, 5, 1, " giri"),
          ("wet_pct", "Quanto è più lento il giro sul bagnato", 0, 60, 0, " %"),
          ("lico_save_pct", "Lico: quanto risparmi a giro", 0, 40, 1, " %"),
          ("lico_cost_s", "Lico: quanto perdi a giro", 0, 10, 2, " s"))
MEASURED = {"lap_s", "fuel_l", "energy_pct", "tank_l", "lico_save_pct", "lico_cost_s"}


class StrategyPage(QWidget):
    key_requested = Signal(str)

    def __init__(self, cfg: dict) -> None:
        super().__init__()
        from coach_lmu import strategy
        self.cfg, self.view = cfg, strategy.StrategyView([])
        self.race, self.by_hand = strategy.saved()
        self._filling = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 20, 26, 20)
        lay.setSpacing(14)
        lay.addWidget(label("Strategia endurance", "h1"))
        self.key_box = QComboBox()
        self.key_box.currentIndexChanged.connect(lambda _i: self.key_requested.emit(self.key_box.currentData() or ""))
        self.key_box.hide()
        lay.addWidget(self.key_box)

        hero, hl = card("hero", (24, 18, 24, 18), 6)
        hl.addWidget(label("IL PIANO", "kicker"))
        self.headline = label("", "h1", wrap=True)
        self.limit = label("", "muted", wrap=True)
        self.verdict = label("", "h2")
        self.why = label("", wrap=True)
        for w in (self.headline, self.limit, self.verdict, self.why):
            hl.addWidget(w)
        row = QHBoxLayout()
        self.copy_btn = QPushButton("Copia per la chat della squadra")
        self.copy_btn.setObjectName("primary")
        self.copy_btn.clicked.connect(self._copy)
        self.save_btn = QPushButton("Salva come file")
        self.save_btn.clicked.connect(self._save_file)
        self.said = label("", "muted")
        for w in (self.copy_btn, self.save_btn, self.said):
            row.addWidget(w)
        row.addStretch(1)
        hl.addLayout(row)
        lay.addWidget(hero)

        self.stint_card, sl = card(margins=(8, 6, 8, 8))
        self.table = table(list(T.COLUMNS), (1,))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        sl.addWidget(self.table)
        self.driven = label("", "muted", wrap=True)
        sl.addWidget(self.driven)
        lay.addWidget(self.stint_card)

        c, cl = card()
        cl.addWidget(label("SE CAMBIA QUALCOSA", "kicker"))
        self.wet = label("", wrap=True)
        cl.addWidget(self.wet)
        cl.addWidget(label(T.SAFETY_CAR, wrap=True))
        cl.addWidget(label(T.ALSO, wrap=True))
        lay.addWidget(c)

        c, cl = card()
        cl.addWidget(label("I DATI DELLA GARA", "kicker"))
        self.source = label("", "muted", wrap=True)
        cl.addWidget(self.source)
        cl.addWidget(label("I tempi di sosta sono esempi: cronometra una sosta in prova libera e correggili.", "warn", wrap=True))
        g = QGridLayout()
        g.setHorizontalSpacing(20)
        g.setVerticalSpacing(8)
        self.boxes: dict[str, QDoubleSpinBox] = {}
        half = (len(FIELDS) + 1) // 2
        for i, (key, text, lo, hi, digits, unit) in enumerate(FIELDS):
            b = QDoubleSpinBox()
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
        lay.addWidget(c)

        c, cl = card()
        cl.addWidget(label("I PILOTI", "kicker"))
        cl.addWidget(label("Uno per riga. Se uno c'è solo in certe ore della gara scrivile accanto, per esempio «Anna 0-3, 5-6».",
                           "muted", wrap=True))
        self.drivers = QPlainTextEdit()
        self.drivers.setFixedHeight(96)
        self.drivers.textChanged.connect(lambda: self._edited("drivers"))
        cl.addWidget(self.drivers)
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
        lay.addWidget(c)

        c, cl = card()
        cl.addWidget(label("IL TUO LICO (LIFT AND COAST)", "kicker"))
        self.lico_note = label("", wrap=True)
        cl.addWidget(self.lico_note)
        lay.addWidget(c)
        lay.addStretch(1)
        self._keep = QTimer(self)
        self._keep.setSingleShot(True)
        self._keep.setInterval(400)
        self._keep.timeout.connect(lambda: strategy.save(self.race, self.by_hand))
        self._fill()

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
            self.race = strategy.with_measured(self.race, view.measured)
        self._fill()

    def _reset(self) -> None:
        from coach_lmu import strategy
        self.by_hand = ""
        self.race = strategy.with_measured(self.race, self.view.measured)
        self._keep.start()
        self._fill()

    def _edited(self, key: str) -> None:
        if self._filling:
            return
        values = {k: b.value() for k, b in self.boxes.items()}
        self.race = replace(self.race, **values, drivers=self.drivers.toPlainText(), double=self.double.isChecked(),
                            start=self.start.text())
        if key in MEASURED:
            self.by_hand = self.view.key_id
        self._keep.start()
        self._show()

    def _fill(self) -> None:
        self._filling = True
        for f in fields(Race):
            if f.name in self.boxes:
                self.boxes[f.name].setValue(getattr(self.race, f.name))
        self.drivers.setPlainText(self.race.drivers)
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
        self.plan = p = plan(r)
        for w in (self.stint_card, self.verdict, self.why, self.limit, self.copy_btn, self.save_btn):
            w.setVisible(p is not None)
        if p is None:
            self.headline.setText("Con questi consumi un pieno non basta per un giro: controlla i dati della gara.")
            self.wet.setText("")
            return
        self.advice = lico(r, p, self.cfg["strategy"]["min_gain_s"])
        self.headline.setText(T.headline(r, p))
        self.limit.setText(T.limit_text(r))
        verdict, why = T.lico_text(r, self.advice, self.lico_measured)
        self.verdict.setText(verdict)
        self.why.setText(why)
        self.wet.setText(T.wet_text(p, plan(in_the_wet(r)), r))
        rows = T.rows(r, p)
        self.table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            for k, v in enumerate(row):
                self.table.setItem(i, k, item(v, False))
        self.table.setFixedHeight(min(len(rows), 12) * 36 + 40)
        self.driven.setText("Tempo di guida: " + ", ".join(f"{n} {T.clock(t)}" for n, t in p.driven().items()))

    # -- for the team --------------------------------------------------------------
    def text(self) -> str:
        return T.shared(self.key_box.currentText(), self.race, self.plan, plan(in_the_wet(self.race)), self.advice, self.lico_measured)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.text())
        self.said.setText("Copiato: incollalo nella chat.")

    def _save_file(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Salva il piano", "piano-gara.txt", "Testo (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.text())
            self.said.setText("Salvato.")
        except OSError as exc:
            self.said.setText(f"Non sono riuscito a salvarlo: {exc.strerror or exc}.")
