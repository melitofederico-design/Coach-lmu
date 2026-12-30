"""From what the driver feels to one setup change at a time (ADR-0017). Pure. Italian text.

The rules are the general ones of vehicle dynamics, not measurements of this car: the app says so,
and the trial decides. Nothing here is a number the app has not measured.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Change:
    id: str
    text: str
    why: str


_C = {c.id: c for c in (
    Change("bias_rear", "Sposta la ripartizione di frenata di un passo verso il posteriore",
           "Le ruote davanti frenano un po' meno e conservano aderenza per girare."),
    Change("bias_front", "Sposta la ripartizione di frenata di un passo verso l'anteriore",
           "Il posteriore frena un po' meno e resta più stabile."),
    Change("abs_up", "Alza l'ABS di un passo", "Interviene prima che le ruote si blocchino."),
    Change("tc_up", "Alza il controllo di trazione di un passo", "Limita prima lo slittamento quando riapri il gas."),
    Change("tc_down", "Abbassa il controllo di trazione di un passo",
           "Il posteriore spinge di più e aiuta l'auto a chiudere la curva."),
    Change("arb_front_soft", "Ammorbidisci di un passo la barra antirollio anteriore",
           "L'asse anteriore guadagna aderenza in appoggio."),
    Change("arb_rear_soft", "Ammorbidisci di un passo la barra antirollio posteriore",
           "L'asse posteriore guadagna aderenza in appoggio."),
    Change("arb_rear_stiff", "Irrigidisci di un passo la barra antirollio posteriore",
           "Sposta aderenza dal posteriore all'anteriore."),
    Change("arb_front_stiff", "Irrigidisci di un passo la barra antirollio anteriore",
           "Sposta aderenza dall'anteriore al posteriore."),
    Change("wing_up", "Aumenta di un passo l'ala posteriore",
           "Più carico dietro nelle curve veloci; perdi un po' di velocità in rettilineo."),
    Change("wing_down", "Riduci di un passo l'ala posteriore",
           "Il bilanciamento va verso l'anteriore nelle curve veloci e guadagni in rettilineo."),
    Change("spring_rear_soft", "Ammorbidisci di un passo le molle posteriori",
           "Il posteriore trova più trazione in uscita."),
    Change("preload_up", "Aumenta di un passo il precarico del differenziale",
           "Le ruote posteriori restano più legate e l'auto è più stabile quando lasci il gas."),
    Change("preload_down", "Riduci di un passo il precarico del differenziale",
           "L'auto gira più liberamente quando lasci il gas."),
)}

BEHAVIOURS = (("under", "Sottosterza (non gira)"), ("over", "Sovrasterza (scappa dietro)"),
              ("lock_front", "Blocca davanti"), ("lock_rear", "Blocca dietro"))
PHASES = (("entry", "In ingresso"), ("mid", "A centro curva"), ("exit", "In uscita"), ("fast", "Nelle curve veloci"))

# the easiest to undo first
_RULES: dict[tuple[str, str], tuple[str, ...]] = {
    ("under", "entry"): ("bias_rear", "arb_front_soft", "preload_down"),
    ("under", "mid"): ("arb_front_soft", "arb_rear_stiff"),
    ("under", "exit"): ("arb_rear_stiff", "arb_front_soft", "tc_down"),
    ("under", "fast"): ("wing_down", "arb_front_soft"),
    ("over", "entry"): ("bias_front", "arb_rear_soft", "preload_up"),
    ("over", "mid"): ("arb_rear_soft", "arb_front_stiff"),
    ("over", "exit"): ("tc_up", "arb_rear_soft", "spring_rear_soft"),
    ("over", "fast"): ("wing_up", "arb_rear_soft"),
    ("lock_front", ""): ("bias_rear", "abs_up"),
    ("lock_rear", ""): ("bias_front", "abs_up"),
}


REVERT = "revert"                # stored like a change: the driver went back to the setup before it


def needs_phase(behaviour: str) -> bool:
    return behaviour in ("under", "over")


def change(change_id: str) -> Change | None:
    return _C.get(change_id)


def options(behaviour: str, phase: str) -> list[Change]:
    return [_C[i] for i in _RULES[(behaviour, phase if needs_phase(behaviour) else "")]]


def suggest(behaviour: str, phase: str, discarded: set[str]) -> Change | None:
    """The first change for this symptom that was not already tried without success, or skipped."""
    return next((c for c in options(behaviour, phase) if c.id not in discarded), None)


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
