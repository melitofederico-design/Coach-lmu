"""The pit wall for the team: shown in a race while somebody else drives the car."""

from __future__ import annotations

from PySide6.QtCore import QLocale, Signal
from PySide6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coach_lmu.coaching import team_it as T
from coach_lmu.core.strategy import Race, parse_drivers
from coach_lmu.core.team import TeamCall
from coach_lmu.ui.widgets import card, label


class TeamCard(QWidget):
    driver_chosen = Signal(str)                          # "": as planned
    car_chosen = Signal(str)                             # "": found alone
    load_typed = Signal(float)                           # 0..1

    def __init__(self) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        c, cl = card(margins=(20, 14, 20, 16), spacing=8)
        lay.addWidget(c)
        cl.addWidget(label("Muretto squadra", "h2"))
        self.call = label("", wrap=True)
        self.state = label("", "muted", wrap=True)
        cl.addWidget(self.call)
        cl.addWidget(self.state)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.car = QComboBox()
        self.car.activated.connect(lambda _i: self.car_chosen.emit(self.car.currentData() or ""))
        self.driver = QComboBox()
        self.driver.activated.connect(lambda _i: self.driver_chosen.emit(self.driver.currentData() or ""))
        self.load = QDoubleSpinBox()
        self.load.setLocale(QLocale(QLocale.Language.Italian))
        self.load.setRange(0, 100)
        self.load.setDecimals(0)
        self.load.setSuffix(" %")
        self.load.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.load.setMinimumWidth(80)
        self.fix = QPushButton("Correggi")
        self.fix.clicked.connect(lambda: self.load.value() > 0 and self.load_typed.emit(self.load.value() / 100))
        for w in (label("Auto", "muted"), self.car, label("Al volante", "muted"), self.driver, label("A bordo adesso", "muted"),
                  self.load, self.fix):
            row.addWidget(w)
        row.addStretch(1)
        cl.addLayout(row)
        self.hide()

    @staticmethod
    def _items(box: QComboBox, first: str, names: list[str]) -> None:
        if [box.itemData(i) for i in range(1, box.count())] == names:
            return
        kept = box.currentData()
        box.clear()
        box.addItem(first, "")
        for n in names:
            box.addItem(n, n)
        box.setCurrentIndex(max(0, box.findData(kept)))

    def show_state(self, t: TeamCall | None, r: Race, cars: tuple[str, ...]) -> None:
        self._items(self.car, "Trovata da sola", list(cars))
        self._items(self.driver, "Come da piano", [d.name for d in parse_drivers(r.drivers)])
        self.call.setText(T.call(t) if t is not None else "")
        self.call.setVisible(bool(self.call.text()))
        self.state.setText(T.state(t, r) if t is not None else T.NO_CAR)
        self.show()

    def driver_changed(self, by_hand: str | None) -> None:
        """After a stop the plan decides again."""
        self.driver.setCurrentIndex(max(0, self.driver.findData(by_hand or "")))
