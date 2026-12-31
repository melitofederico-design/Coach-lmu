"""An LMU setup (.svm text): the settings that matter, what can move, what differs (ADR-0018). Pure.

Each line of the file is ``Name=index//label``. The index is the position in the garage menu, the label
is what the game shows, in the game's language. Checked on 70 files of 12 cars: a higher index always
goes the same way (more rear bias, more wing, stiffer, higher, more toe-in), also where the label counts
down. The labels "(soft)" and "(hard)" mark the ends of the range; index 0 is always the lower end.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

PAIRS = {"FRONTLEFT": "FRONT", "FRONTRIGHT": "FRONT", "REARLEFT": "REAR", "REARRIGHT": "REAR"}
_WHEEL = (("RideHeight", "Altezza da terra"), ("Spring", "Molle"), ("Packer", "Tamponi"), ("Camber", "Campanatura"),
          ("Pressure", "Pressione gomme"), ("SlowBump", "Ammortizzatori, compressione lenta"),
          ("FastBump", "Ammortizzatori, compressione veloce"), ("SlowRebound", "Ammortizzatori, estensione lenta"),
          ("FastRebound", "Ammortizzatori, estensione veloce"))
NAMES = {
    "CONTROLS.RearBrake": "Ripartizione di frenata",
    "CONTROLS.BrakeMigration": "Migrazione di frenata",
    "CONTROLS.BrakePressure": "Pressione dei freni",
    "CONTROLS.AntilockBrakeSystemMap": "Mappa ABS",
    "CONTROLS.TractionControlMap": "Controllo di trazione",
    "CONTROLS.TCPowerCutMap": "Controllo di trazione, taglio di potenza",
    "CONTROLS.TCSlipAngleMap": "Controllo di trazione, angolo di deriva",
    "CONTROLS.SteerLock": "Angolo di sterzo",
    "REARWING.RW": "Ala posteriore",
    "FRONTWING.FW": "Aerodinamica anteriore",
    "SUSPENSION.FrontAntiSway": "Barra antirollio anteriore",
    "SUSPENSION.RearAntiSway": "Barra antirollio posteriore",
    "SUSPENSION.FrontToeIn": "Convergenza anteriore",
    "SUSPENSION.RearToeIn": "Convergenza posteriore",
    "SUSPENSION.Front3rdSpring": "Terzo elemento anteriore, molla",
    "SUSPENSION.Front3rdPacker": "Terzo elemento anteriore, tamponi",
    "SUSPENSION.Rear3rdSpring": "Terzo elemento posteriore, molla",
    "SUSPENSION.Rear3rdPacker": "Terzo elemento posteriore, tamponi",
    "DRIVELINE.DiffPreload": "Differenziale, precarico",
    "DRIVELINE.DiffPower": "Differenziale, in accelerazione",
    "DRIVELINE.DiffCoast": "Differenziale, in rilascio",
    "DRIVELINE.RatioSet": "Rapporti del cambio",
    "ENGINE.RegenerationMap": "Recupero di energia",
    "BODYAERO.BrakeDuct": "Prese dei freni anteriori",
    "BODYAERO.BrakeDuctRear": "Prese dei freni posteriori",
    **{f"{end}.{k}": f"{name} {where}" for end, where in (("FRONT", "davanti"), ("REAR", "dietro")) for k, name in _WHEEL},
}
_FIXED = re.compile(r"^(n/?[ad]|non-adjustable|non regolabile|fixed|fiss[oa]|linked|collegat[oa])$", re.I)
_LOW = re.compile(r"\((soft|morbid[oa]|lowest)\)", re.I)
_HIGH = re.compile(r"\((hard|dur[oa]|highest|100%)\)", re.I)
_LINE = re.compile(r"^(\w+?)Setting=(-?\d+)//(.*)$")


@dataclass(frozen=True)
class Value:
    index: int
    right: int                    # same as index, unless the two sides of an axle differ
    label: str


@dataclass(frozen=True)
class CarSetup:
    car: str                      # the game's class string, e.g. "Ford_Mustang_LMGT3 GT3 WEC2026"
    values: dict[str, Value]

    def can_move(self, field: str, step: int) -> bool:
        """False when the car lacks the setting or it is at a known end; an unmarked upper end is not known."""
        v = self.values.get(field)
        if v is None or _FIXED.match(v.label.split(" sx / ")[0]):
            return False
        if step < 0:
            return min(v.index, v.right) > 0 and not _LOW.search(v.label)
        return not _HIGH.search(v.label)

    def to_json(self) -> str:
        return json.dumps({"car": self.car, "values": {k: [v.index, v.right, v.label] for k, v in self.values.items()}},
                          ensure_ascii=False)

    @staticmethod
    def from_json(text: str) -> "CarSetup":
        d = json.loads(text)
        return CarSetup(d["car"], {k: Value(*v) for k, v in d["values"].items()})


def parse(text: str) -> CarSetup | None:
    car, section, raw = "", "", {}
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("VehicleClassSetting="):
            car = line.split("=", 1)[1].strip('"')
        elif line.startswith("["):
            section = line.strip("[]")
        elif m := _LINE.match(line):
            raw[f"{section}.{m[1]}"] = (int(m[2]), m[3].strip())
    values = {}
    for key, (index, text_) in raw.items():
        sec, name = key.split(".", 1)
        end = PAIRS.get(sec)
        if end and sec.endswith("RIGHT"):
            continue
        right = raw.get(f"{sec.replace('LEFT', 'RIGHT')}.{name}", (index, text_)) if end else (index, text_)
        field = f"{end}.{name}" if end else key
        if field in NAMES:
            values[field] = Value(index, right[0], text_ if right[0] == index else f"{text_} sx / {right[1]} dx")
    return CarSetup(car, values) if car and values else None


@dataclass(frozen=True)
class Difference:
    field: str
    before: Value
    after: Value

    @property
    def step(self) -> int:
        a, b = self.before.index + self.before.right, self.after.index + self.after.right
        return (b > a) - (b < a)

    def as_text(self) -> str:
        return f"{NAMES[self.field]}: {self.before.label} → {self.after.label}"


def differences(a: CarSetup, b: CarSetup) -> list[Difference]:
    """By position, not by label: the label changes with the language of the game."""
    return [Difference(f, a.values[f], b.values[f]) for f in NAMES
            if f in a.values and f in b.values
            and (a.values[f].index, a.values[f].right) != (b.values[f].index, b.values[f].right)]


def uneven(s: CarSetup) -> list[str]:
    return [f"{NAMES[f]}: {v.label}" for f, v in s.values.items() if v.index != v.right]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def same_car(game_model: str, setup_car: str) -> bool:
    """``Ford Mustang LMGT3`` (telemetry) against ``Ford_Mustang_LMGT3 GT3 WEC2026`` (setup file)."""
    w = _words(game_model)
    return bool(w) and w <= _words(setup_car.replace("_", " "))


def same_track(game_track: str, folder: str) -> bool:
    return "".join(sorted(_words(game_track))) == "".join(sorted(_words(folder)))
