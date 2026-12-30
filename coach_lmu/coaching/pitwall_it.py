"""What the pit wall says and shows (ADR-0031). Pure.

Little and only when it is sure: a new lap for the stop, or lift and coast, must hold for a few laps before it is spoken.
"""

from __future__ import annotations

from coach_lmu.core.pitwall import Call


def _n(v: float, digits: int = 2) -> str:
    return f"{v:.{digits}f}".replace(".", ",")


def _laps(n: int) -> str:
    return "1 giro" if n == 1 else f"{n} giri"


def work(c: Call) -> str:
    return "benzina e gomme" if c.tyres else "solo benzina"


def target(c: Call) -> str:
    return f"{_n(c.lico.target)}{'%' if c.lico.energy else ' l'} a giro"


def stop_line(c: Call) -> str:
    if c.box is None:
        return "Arrivi in fondo senza soste"
    to = c.box - c.lap
    return "Box alla fine di questo giro" if to <= 0 else f"Box alla fine del giro {c.box}, tra {_laps(to)}"


def detail(c: Call) -> str:
    if c.box is None:
        return f"Al traguardo: {_laps(c.laps_left)}"
    return f"{work(c).capitalize()}, riparti con il {round(c.fill * 100)}%"


def pace_line(c: Call) -> str:
    unit = "%" if c.energy else " l"
    if c.lico is not None:
        return f"Lico: {target(c)}, ora {_n(c.used)}"
    return f"Spingi: {_n(c.used)}{unit} a giro" + ("" if c.measured else ", dal piano")


def panel(c: Call | None) -> str:
    """The whole call for the window of the app."""
    if c is None:
        return ""
    lines = [f"Muretto, giro {c.lap}: ne restano {c.laps_left}, {'1 sosta' if c.stops_left == 1 else f'{c.stops_left} soste'}.",
             f"{stop_line(c)}. {detail(c)}."]
    if c.window is not None and c.window[0] < c.window[1]:
        lines.append(f"Finestra: dal giro {c.window[0]} al {c.window[1]} senza aggiungere soste.")
    if c.driver:
        lines.append(f"Alla sosta sale {c.driver}.")
    lines.append(pace_line(c) + ".")
    if not c.measured:
        lines.append("Consumi ancora presi dal piano: servono 2 giri puliti.")
    return "\n".join(lines)


class WallCoach:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.reset()

    def reset(self) -> None:
        self._stop = None                                    # which stop the calls below are about
        self._called: set[int] = set()
        self._box = self._stops = None                       # as last known to the driver
        self._lico = False
        self._sc = False
        self._held: dict[str, tuple[object, int]] = {}       # what -> (value, since lap)

    def _sure(self, what: str, value: object, lap: int) -> bool:
        old = self._held.get(what)
        if old is None or old[0] != value:
            self._held[what] = (value, lap)
            return self.cfg["sure_laps"] <= 1
        return lap - old[1] >= self.cfg["sure_laps"] - 1

    def on_call(self, c: Call | None, stops_made: int) -> list[str]:
        """The sentences for this lap, the most urgent first."""
        if c is None:
            return []
        out: list[str] = []
        if stops_made != self._stop:                         # a new stint, everything starts again
            self._stop, self._called = stops_made, set()
            self._box = self._stops = None
            self._held.pop("box", None), self._held.pop("stops", None)
        if c.safety_car and not self._sc and c.box is not None:
            out.append("Safety car. Se la corsia box è aperta, fermati adesso." if c.window[0] <= c.lap
                       else "Safety car. Resta fuori, è presto per fermarsi.")
        self._sc = c.safety_car
        if c.box is not None:
            to = c.box - c.lap
            if to <= 0 and 0 not in self._called:
                self._called |= {0, 1}
                out.append(f"Box alla fine di questo giro. {work(c).capitalize()}.")
            elif 0 < to <= self.cfg["warn_laps"] and 1 not in self._called:
                self._called.add(1)
                out.append(f"Box tra {_laps(to)}. {work(c).capitalize()}.")
        if not c.measured or c.safety_car:
            return out
        want = c.lico is not None
        if self._sure("lico", want, c.lap) and want != self._lico:
            self._lico = want
            out.append(f"Fai lico. Obiettivo {_n(c.lico.target)} {'per cento' if c.lico.energy else 'litri'} a giro. Togli una sosta."
                       if want else "Basta lico. Puoi spingere.")
            self._box, self._stops = c.box, c.stops_left     # the change is explained already
            return out
        sure_stops, sure_box = self._sure("stops", c.stops_left, c.lap), self._sure("box", c.box, c.lap)
        if self._stops is None:
            self._stops, self._box = c.stops_left, c.box
        elif sure_stops and c.stops_left != self._stops and not want:
            out.append("Serve una sosta in più." if c.stops_left > self._stops else "Basta una sosta in meno.")
            self._stops, self._box = c.stops_left, c.box
        elif sure_box and c.box is not None and self._box is not None and c.box != self._box and not self._called:
            why = "Consumi più del previsto" if c.box < self._box else "Consumi meno del previsto"
            out.append(f"{why}. Sosta al giro {c.box}, non {self._box}.")
            self._box = c.box
        return out
