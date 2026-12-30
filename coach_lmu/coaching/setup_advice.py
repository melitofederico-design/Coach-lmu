"""From what the driver feels to one change of *this* setup (ADR-0018). Pure. Italian text.

Which setting to touch is general vehicle dynamics; whether the car has it, its value and its limits
come from the driver's own file. The lap times decide.
"""

from __future__ import annotations

from dataclasses import dataclass

from coach_lmu.core.carsetup import NAMES, CarSetup, Difference

BEHAVIOURS = (("under", "Sottosterza (non gira)"), ("over", "Sovrasterza (scappa dietro)"),
              ("lock_front", "Blocca davanti"), ("lock_rear", "Blocca dietro"), ("kerbs", "Salta sui cordoli"))
PHASES = (("entry", "In ingresso"), ("mid", "A centro curva"), ("exit", "In uscita"), ("fast", "Nelle curve veloci"))

BIAS, PRESSURE, ABS = "CONTROLS.RearBrake", "CONTROLS.BrakePressure", "CONTROLS.AntilockBrakeSystemMap"
TC, CUT, SLIP = "CONTROLS.TractionControlMap", "CONTROLS.TCPowerCutMap", "CONTROLS.TCSlipAngleMap"
ARB_F, ARB_R, TOE_R = "SUSPENSION.FrontAntiSway", "SUSPENSION.RearAntiSway", "SUSPENSION.RearToeIn"
WING, PRELOAD = "REARWING.RW", "DRIVELINE.DiffPreload"

# (field, direction): the direction in words and why. Steps are positions in the garage menu.
_MOVES: dict[tuple[str, int], tuple[str, str]] = {
    (BIAS, +1): ("un passo verso il posteriore", "Le ruote davanti frenano un po' meno e tengono aderenza per girare."),
    (BIAS, -1): ("un passo verso l'anteriore", "Il posteriore frena un po' meno e resta più stabile."),
    (PRESSURE, -1): ("un passo in meno", "A pedale premuto a fondo le ruote arrivano meno facilmente al bloccaggio."),
    (ABS, -1): ("un passo in meno", "LMU indica la mappa più alta come la più sottosterzante."),
    (ABS, +1): ("un passo in più", "LMU indica la mappa più alta come la più sottosterzante: l'ingresso è più stabile."),
    (TC, +1): ("un passo in più", "Interviene prima quando le ruote slittano."),
    (TC, -1): ("un passo in meno", "Lascia slittare di più il posteriore e aiuta a chiudere la curva."),
    (CUT, +1): ("un passo in più", "Quando interviene toglie più potenza."),
    (CUT, -1): ("un passo in meno", "Quando interviene toglie meno potenza."),
    (SLIP, +1): ("un passo in più", "Interviene prima quando il posteriore va di traverso."),
    (SLIP, -1): ("un passo in meno", "Lascia ruotare di più l'auto con il gas."),
    (ARB_F, -1): ("un passo più morbida", "L'anteriore guadagna aderenza in appoggio."),
    (ARB_F, +1): ("un passo più dura", "Sposta aderenza dall'anteriore al posteriore."),
    (ARB_R, -1): ("un passo più morbida", "Il posteriore guadagna aderenza in appoggio."),
    (ARB_R, +1): ("un passo più dura", "Sposta aderenza dal posteriore all'anteriore."),
    (TOE_R, +1): ("un passo in più", "Il posteriore è più stabile; scalda un po' di più le gomme."),
    (WING, +1): ("un passo in più", "Più carico dietro nelle curve veloci, un po' meno velocità in rettilineo."),
    (WING, -1): ("un passo in meno", "Sposta il bilanciamento in avanti nelle curve veloci e guadagni in rettilineo."),
    (PRELOAD, +1): ("un passo in più", "L'auto è più stabile quando lasci il gas. Non tutti lo trovano efficace in LMU."),
    (PRELOAD, -1): ("un passo in meno", "L'auto gira più liberamente quando lasci il gas. Non tutti lo trovano efficace in LMU."),
    ("FRONT.Spring", -1): ("un passo più morbide", "L'anteriore guadagna aderenza; controlla che non tocchi sotto."),
    ("REAR.Spring", -1): ("un passo più morbide", "Il posteriore guadagna aderenza e trazione."),
    ("REAR.RideHeight", +1): ("un passo più alta", "Sposta il bilanciamento aerodinamico in avanti."),
    ("REAR.RideHeight", -1): ("un passo più bassa", "Sposta il bilanciamento aerodinamico verso il posteriore."),
    ("FRONT.SlowBump", -1): ("un passo più morbida", "Il peso arriva sull'anteriore in modo più graduale quando freni e inserisci."),
    ("FRONT.FastBump", -1): ("un passo più morbida", "La sospensione anteriore assorbe meglio il colpo."),
    ("REAR.FastBump", -1): ("un passo più morbida", "La sospensione posteriore assorbe meglio il colpo."),
}

# the easiest to undo first
_RULES: dict[tuple[str, str], tuple[tuple[str, int], ...]] = {
    ("under", "entry"): ((BIAS, +1), (ABS, -1), (ARB_F, -1), ("FRONT.SlowBump", -1), (PRELOAD, -1)),
    ("under", "mid"): ((ARB_F, -1), (ARB_R, +1), ("FRONT.Spring", -1), ("REAR.RideHeight", +1)),
    ("under", "exit"): ((SLIP, -1), (TC, -1), (ARB_R, +1), (ARB_F, -1)),
    ("under", "fast"): (("REAR.RideHeight", +1), (WING, -1), (ARB_F, -1)),
    ("over", "entry"): ((BIAS, -1), (ABS, +1), (TOE_R, +1), (PRELOAD, +1), (ARB_R, -1)),
    ("over", "mid"): ((ARB_R, -1), (ARB_F, +1), ("REAR.Spring", -1), ("REAR.RideHeight", -1)),
    ("over", "exit"): ((CUT, +1), (SLIP, +1), (TC, +1), (ARB_R, -1), ("REAR.Spring", -1), (TOE_R, +1)),
    ("over", "fast"): ((WING, +1), ("REAR.RideHeight", -1), (ARB_R, -1)),
    ("lock_front", ""): ((BIAS, +1), (PRESSURE, -1)),
    ("lock_rear", ""): ((BIAS, -1), (PRESSURE, -1)),
    ("kerbs", ""): (("REAR.FastBump", -1), ("FRONT.FastBump", -1)),
}


@dataclass(frozen=True)
class Change:
    field: str
    step: int
    text: str
    why: str

    @property
    def id(self) -> tuple[str, int]:
        return self.field, self.step


def needs_phase(behaviour: str) -> bool:
    return behaviour in ("under", "over")


def suggest(setup: CarSetup, behaviour: str, phase: str, discarded: set[tuple[str, int]],
            labels: dict[tuple[str, int], str] | None = None) -> Change | None:
    """The first change for this symptom that this car can make and that was not already tried in vain or skipped.

    ``labels``: what the game calls each position, as far as the driver's own files for this car show it.
    """
    for field, step in _RULES[(behaviour, phase if needs_phase(behaviour) else "")]:
        if (field, step) in discarded or not setup.can_move(field, step):
            continue
        how, why = _MOVES[field, step]
        v = setup.values[field]
        target = (labels or {}).get((field, v.index + step)) if v.index == v.right else None
        now = f"da {v.label} a {target}" if target else f"ora {v.label}"
        return Change(field, step, f"{NAMES[field]}: {how} ({now})", why)
    return None


def changes_text(diffs: list[Difference]) -> str:
    return "\n".join(d.as_text() for d in diffs)


def verdict_text(v) -> str:
    s = lambda x: f"{abs(x):.2f} s".replace(".", ",")
    if v.kind == "waiting":
        return f"Guida qualche giro valido con la modifica: finora sono {v.laps}, ne servono almeno 3."
    if v.kind == "no_base":
        return "Non confrontabile: prima della modifica avevi troppo pochi giri validi."
    if v.kind == "fuel":
        return "Non confrontabile: hai guidato con un carico di benzina troppo diverso da prima."
    if v.kind == "unclear":
        return f"Nessuna differenza chiara: conta solo oltre {s(v.noise_s)}. Tienila se l'auto ti piace di più."
    word = "più veloce" if v.kind == "better" else "più lento"
    end = "Tienila." if v.kind == "better" else "Torna al valore di prima."
    return f"Giro tipico {s(v.change_s)} {word}. {end}"
