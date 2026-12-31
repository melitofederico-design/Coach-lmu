"""From what the driver feels to one change of *this* setup (ADR-0018). Pure. Italian text.

Which setting to touch is general vehicle dynamics; whether the car has it, its value and its limits
come from the driver's own file. The lap times decide.
"""

from __future__ import annotations

from dataclasses import dataclass

from coach_lmu.core import track
from coach_lmu.core.balance import Finding
from coach_lmu.core.carsetup import NAMES, CarSetup, Difference
from coach_lmu.core.heat import HeatBalance
from coach_lmu.core.setup import Facts, OwnWindow

# what the driver can feel, by theme
THEMES = (
    ("balance", "Come curva", (("under", "Sottosterza (non gira)"), ("over", "Sovrasterza (scappa dietro)"),
                               ("lazy", "Lenta nei cambi di direzione"), ("nervous", "Nervosa sul dritto"))),
    ("brakes", "Frenata", (("lock_front", "Blocca davanti"), ("lock_rear", "Blocca dietro"), ("lock_inner", "Blocca la ruota interna"),
                           ("unstable", "Si scompone appena freni"), ("long", "Frena poco"))),
    ("traction", "Trazione", (("spin", "Pattina in uscita"), ("tc_cuts", "Il controllo di trazione taglia troppo"))),
    ("bumps", "Cordoli e fondo", (("kerbs", "Salta sui cordoli"), ("bottoms", "Tocca sotto"))),
    ("tyres", "Gomme e gara", (("hot", "Gomme troppo calde"), ("cold", "Gomme fredde"),
                               ("front_hotter", "Davanti più calde che dietro"), ("rear_hotter", "Dietro più calde che davanti"), ("wear_front", "Consuma davanti"),
                               ("wear_rear", "Consuma dietro"), ("late_under", "A fine stint non gira"),
                               ("late_over", "A fine stint scappa dietro"), ("wet", "Difficile sul bagnato"))),
)
BEHAVIOURS = tuple(b for _, _, group in THEMES for b in group)
PHASES = (("entry", "In ingresso"), ("mid", "A centro curva"), ("exit", "In uscita"), ("fast", "Nelle curve veloci"))

BIAS, PRESSURE, ABS = "CONTROLS.RearBrake", "CONTROLS.BrakePressure", "CONTROLS.AntilockBrakeSystemMap"
TC, CUT = "CONTROLS.TractionControlMap", "CONTROLS.TCPowerCutMap"      # the slip angle map: sources disagree (Q23)
ARB_F, ARB_R = "SUSPENSION.FrontAntiSway", "SUSPENSION.RearAntiSway"
TOE_F, TOE_R = "SUSPENSION.FrontToeIn", "SUSPENSION.RearToeIn"
WING, PRELOAD = "REARWING.RW", "DRIVELINE.DiffPreload"
DUCT_F, DUCT_R = "BODYAERO.BrakeDuct", "BODYAERO.BrakeDuctRear"
SPRING_F, SPRING_R, HEIGHT_F, HEIGHT_R = "FRONT.Spring", "REAR.Spring", "FRONT.RideHeight", "REAR.RideHeight"
PACK_F, PACK_R, PACK3_F = "FRONT.Packer", "REAR.Packer", "SUSPENSION.Front3rdPacker"
FAST_F, FAST_R, FREB_R = "FRONT.FastBump", "REAR.FastBump", "REAR.FastRebound"
TYRE_F, TYRE_R = "FRONT.Pressure", "REAR.Pressure"

# how sure the direction is (ADR-0034)
GAME, LMU, GUIDE, WET, FORUM, RULE = "game", "lmu", "guide", "wet", "forum", "rule"
# where it was read, and the classes that source is about: () all of them
SOURCES = {GAME: ("Fonte: il gioco, dai nomi che dà alle regolazioni.", ()),
           LMU: ("Fonte: guida ufficiale di LMU per le LMP3.", ("LMP3",)),
           GUIDE: ("Fonte: guide di piloti per Hypercar e GT3 in LMU.", ("Hyper", "GT3")),
           WET: ("Fonte: una guida per le Hypercar sul bagnato, senza misure.", ("Hyper",)),
           FORUM: ("Fonte: singoli piloti per LMU. Meno sicura delle altre.", ()),
           RULE: ("Regola generale: per LMU non ho trovato una fonte.", ())}


def source_text(source: str, car: str) -> str:
    """The source, and a warning when it is about other classes than ``car``'s."""
    text, classes = SOURCES[source]
    if classes and not any(c.lower() in car.lower() for c in classes):
        text += " Non parla della categoria della tua auto: la direzione può valere, la quantità no."
    return text


# (field, direction): the direction in words, why, what it can make worse, how sure. Steps are positions in the garage menu.
_MOVES: dict[tuple[str, int], tuple[str, str, str, str]] = {
    (BIAS, +1): ("un passo verso il posteriore", "Le ruote davanti frenano un po' meno e tengono aderenza per girare.",
                 "il posteriore può bloccarsi, soprattutto a gomme finite", GUIDE),
    (BIAS, -1): ("un passo verso l'anteriore", "Il posteriore frena un po' meno e resta più stabile.",
                 "un po' più di sottosterzo in ingresso", GUIDE),
    (PRESSURE, -1): ("un passo in meno", "A pedale premuto a fondo le ruote arrivano meno facilmente al bloccaggio.",
                     "la frenata si allunga", FORUM),
    (PRESSURE, +1): ("un passo in più", "A pedale premuto a fondo hai più forza frenante.", "le ruote bloccano prima", FORUM),
    (ABS, -1): ("un passo in meno", "LMU indica la mappa più alta come la più sottosterzante.", "meno protezione dal bloccaggio", GAME),
    (ABS, +1): ("un passo in più", "Interviene di più; LMU indica la mappa più alta come la più sottosterzante, quindi stabile.",
                "l'auto gira meno mentre freni", GAME),
    (TC, +1): ("un passo in più", "Interviene prima quando le ruote slittano.",
                "meno spinta in uscita; ai valori più alti LMU avvisa che cala anche la velocità massima", GUIDE),
    (TC, -1): ("un passo in meno", "Lascia slittare di più il posteriore e aiuta a chiudere la curva.",
               "il posteriore perdona meno e si consuma di più", GUIDE),
    (CUT, +1): ("un passo in più", "Quando interviene toglie più potenza.", "meno spinta in uscita", GUIDE),
    (CUT, -1): ("un passo in meno", "Quando interviene toglie meno potenza.", "il posteriore perdona meno", GUIDE),
    (ARB_F, -1): ("un passo più morbida", "L'anteriore guadagna aderenza in appoggio.", "auto un po' meno stabile", LMU),
    (ARB_F, +1): ("un passo più dura", "Sposta aderenza dall'anteriore al posteriore.", "più sottosterzo", LMU),
    (ARB_R, -1): ("un passo più morbida", "Il posteriore guadagna aderenza in appoggio e quando acceleri.",
                  "più sottosterzo, risposta più lenta", LMU),
    (ARB_R, +1): ("un passo più dura", "Sposta aderenza dal posteriore all'anteriore.", "posteriore più nervoso con il gas e sui cordoli", LMU),
    (TOE_F, +1): ("un passo in più verso l'interno", "L'auto è più stabile alle alte velocità.",
                  "inserimento più lento, gomme davanti che scaldano di più", LMU),
    (TOE_F, -1): ("un passo in meno", "L'inserimento è più pronto e le gomme davanti strisciano meno.", "meno stabile sul dritto", LMU),
    (TOE_R, +1): ("un passo in più", "Il posteriore è più stabile quando entri in curva.",
                  "l'auto ruota meno, gomme dietro che scaldano di più", LMU),
    (TOE_R, -1): ("un passo in meno", "Aiuta la rotazione a centro curva.", "posteriore meno stabile", LMU),
    (WING, +1): ("un passo in più", "Più carico dietro nelle curve veloci.", "meno velocità in rettilineo, gira un po' meno nel veloce", GUIDE),
    (WING, -1): ("un passo in meno", "Sposta il bilanciamento in avanti nelle curve veloci e guadagni in rettilineo.",
                 "posteriore più leggero nel veloce", GUIDE),
    (PRELOAD, +1): ("un passo in più", "L'auto è più stabile quando lasci il gas. Non tutti lo trovano efficace in LMU.",
                    "più sottosterzo in ingresso", LMU),
    (PRELOAD, -1): ("un passo in meno", "L'auto gira più liberamente quando lasci il gas. Non tutti lo trovano efficace in LMU.",
                    "posteriore meno stabile quando lasci il gas", LMU),
    (SPRING_F, -1): ("un passo più morbide", "L'anteriore guadagna aderenza.", "l'auto si abbassa di più e può toccare sotto", LMU),
    (SPRING_F, +1): ("un passo più dure", "I cambi di direzione sono più pronti.", "più sottosterzo, peggio sui cordoli", GUIDE),
    (SPRING_R, -1): ("un passo più morbide", "Il posteriore guadagna aderenza e trazione.", "cambi di direzione più lenti, più sottosterzo", LMU),
    (SPRING_R, +1): ("un passo più dure", "L'auto ruota di più quando acceleri.", "meno trazione in uscita", LMU),
    (HEIGHT_F, +1): ("un passo più alta", "Il fondo si allontana dalla pista.", "meno carico davanti, più sottosterzo nel veloce", GUIDE),
    (HEIGHT_R, +1): ("un passo più alta", "Sposta il bilanciamento aerodinamico in avanti: l'anteriore è più incisivo in ingresso.",
                     "posteriore più leggero in ingresso e nel veloce", LMU),
    (HEIGHT_R, -1): ("un passo più bassa", "Sposta il bilanciamento aerodinamico verso il posteriore.",
                     "più sottosterzo, e può toccare sotto", LMU),
    (PACK_F, +1): ("un passo in più", "Ferma prima la sospensione, così il fondo non tocca, senza alzare l'auto.",
                   "quando la sospensione ci arriva l'anteriore diventa rigido e gira meno", LMU),
    (PACK_R, +1): ("un passo in più", "Ferma prima la sospensione, così il fondo non tocca, senza alzare l'auto.",
                   "quando la sospensione ci arriva il posteriore può scappare", LMU),
    (PACK3_F, +1): ("un passo in più", "Limita quanto l'anteriore si abbassa in velocità.", "anteriore più rigido nel veloce", LMU),
    (FAST_F, -1): ("un passo più morbida", "La sospensione anteriore assorbe meglio il colpo.", "auto meno precisa", GUIDE),
    (FAST_R, -1): ("un passo più morbida", "La sospensione posteriore assorbe meglio il colpo.", "auto meno precisa", GUIDE),
    (FREB_R, -1): ("un passo più morbida", "Dopo il cordolo la ruota dietro torna a terra prima.", "auto meno precisa", FORUM),
    (DUCT_F, -1): ("un passo più aperte", "Raffreddano di più freni e gomme davanti.", "più tempo per scaldarle a inizio stint", LMU),
    (DUCT_F, +1): ("un passo più chiuse", "Tengono più calore in freni e gomme davanti.", "i freni possono scaldarsi troppo", LMU),
    (DUCT_R, -1): ("un passo più aperte", "Raffreddano di più freni e gomme dietro.", "più tempo per scaldarle a inizio stint", LMU),
    (DUCT_R, +1): ("un passo più chiuse", "Tengono più calore in freni e gomme dietro.", "i freni possono scaldarsi troppo", LMU),
    (TYRE_F, -1): ("un passo in meno", "LMU consiglia di partire dalla pressione minima.", "risposta più lenta a gomma fredda", LMU),
    (TYRE_R, -1): ("un passo in meno", "LMU consiglia di partire dalla pressione minima.", "risposta più lenta a gomma fredda", LMU),
}

# more (+1) or less (-1) rotation, and where: a change must not feed another problem seen in the laps
_ALL = ("entry", "mid", "exit", "fast")
_EFFECT: dict[tuple[str, int], tuple[int, tuple[str, ...]]] = {
    (BIAS, +1): (+1, ("entry",)), (BIAS, -1): (-1, ("entry",)),
    (ABS, -1): (+1, ("entry",)), (ABS, +1): (-1, ("entry",)),
    (TC, -1): (+1, ("exit",)), (TC, +1): (-1, ("exit",)),
    (CUT, -1): (+1, ("exit",)), (CUT, +1): (-1, ("exit",)),
    (ARB_F, -1): (+1, _ALL), (ARB_F, +1): (-1, _ALL),
    (ARB_R, +1): (+1, _ALL), (ARB_R, -1): (-1, _ALL),
    (TOE_R, +1): (-1, _ALL), (TOE_R, -1): (+1, _ALL),
    (TOE_F, +1): (-1, ("entry",)), (TOE_F, -1): (+1, ("entry",)),
    (WING, -1): (+1, ("fast",)), (WING, +1): (-1, ("fast",)),
    (PRELOAD, -1): (+1, ("entry",)), (PRELOAD, +1): (-1, ("entry",)),
    (SPRING_F, -1): (+1, ("mid", "fast")), (SPRING_F, +1): (-1, ("mid", "fast")),
    (SPRING_R, -1): (-1, ("mid", "exit", "fast")), (SPRING_R, +1): (+1, ("mid", "exit", "fast")),
    (HEIGHT_R, +1): (+1, ("entry", "fast")), (HEIGHT_R, -1): (-1, ("entry", "fast")),
    (HEIGHT_F, +1): (-1, ("entry", "fast")),
    (PACK_F, +1): (-1, ("fast",)), (PACK3_F, +1): (-1, ("fast",)), (PACK_R, +1): (+1, ("fast",)),
}

# Direction confirmed by a source on LMU, or by the game's own text (ADR-0022). The engineer proposes only these.
CONFIRMED = frozenset(m for m in _MOVES if m[0] in (BIAS, ABS, TC, CUT, ARB_F, ARB_R, HEIGHT_R))

# the easiest to undo first
_RULES: dict[tuple[str, str], tuple[tuple[str, int], ...]] = {
    ("under", "entry"): ((BIAS, +1), (ABS, -1), (ARB_F, -1), (TOE_F, -1), (PRELOAD, -1), (HEIGHT_R, +1)),
    ("under", "mid"): ((ARB_F, -1), (ARB_R, +1), (SPRING_F, -1), (TOE_R, -1), (HEIGHT_R, +1)),
    ("under", "exit"): ((TC, -1), (ARB_R, +1), (ARB_F, -1), (SPRING_R, +1)),
    ("under", "fast"): ((HEIGHT_R, +1), (WING, -1), (ARB_F, -1), (SPRING_F, -1)),
    ("over", "entry"): ((BIAS, -1), (ABS, +1), (TOE_R, +1), (PRELOAD, +1), (ARB_R, -1), (HEIGHT_R, -1)),
    ("over", "mid"): ((ARB_R, -1), (ARB_F, +1), (TOE_R, +1), (SPRING_R, -1), (HEIGHT_R, -1)),
    ("over", "exit"): ((CUT, +1), (TC, +1), (ARB_R, -1), (SPRING_R, -1), (TOE_R, +1)),
    ("over", "fast"): ((WING, +1), (HEIGHT_R, -1), (ARB_R, -1), (TOE_R, +1)),
    ("lazy", ""): ((TOE_F, -1), (ARB_R, +1), (SPRING_R, +1), (SPRING_F, +1), (ARB_F, +1)),
    ("nervous", ""): ((TOE_F, +1), (TOE_R, +1), (WING, +1)),
    ("lock_front", ""): ((BIAS, +1), (ABS, +1), (PRESSURE, -1)),
    ("lock_rear", ""): ((BIAS, -1), (ABS, +1), (PRESSURE, -1)),
    ("lock_inner", ""): ((ARB_F, -1), (BIAS, +1), (ABS, +1), (PRESSURE, -1)),
    ("unstable", ""): ((BIAS, -1), (ABS, +1), (TOE_R, +1), (PRELOAD, +1), (HEIGHT_R, -1)),
    ("long", ""): ((PRESSURE, +1), (BIAS, +1), (WING, +1)),
    ("spin", ""): ((TC, +1), (CUT, +1), (ARB_R, -1), (SPRING_R, -1)),
    ("tc_cuts", ""): ((CUT, -1), (TC, -1)),
    ("kerbs", ""): ((FAST_R, -1), (FAST_F, -1), (FREB_R, -1), (ARB_R, -1)),
    ("bottoms", ""): ((PACK_F, +1), (PACK3_F, +1), (HEIGHT_F, +1), (PACK_R, +1), (HEIGHT_R, +1)),
    ("hot", ""): ((TYRE_F, -1), (TYRE_R, -1), (DUCT_F, -1), (DUCT_R, -1), (TOE_F, -1)),
    ("cold", ""): ((DUCT_F, +1), (DUCT_R, +1), (TOE_F, +1)),
    ("front_hotter", ""): ((DUCT_F, -1), (DUCT_R, +1), (TOE_F, -1)),
    ("rear_hotter", ""): ((DUCT_R, -1), (DUCT_F, +1), (TOE_F, +1), (TOE_R, -1)),
    ("wear_front", ""): ((TYRE_F, -1), (TOE_F, -1), (ARB_F, -1), (BIAS, +1)),
    ("wear_rear", ""): ((TYRE_R, -1), (TC, +1), (CUT, +1), (ARB_R, -1), (BIAS, -1)),
    ("late_under", ""): ((BIAS, +1), (ARB_F, -1), (TOE_F, -1)),
    ("late_over", ""): ((BIAS, -1), (TC, +1), (ARB_R, -1), (PRELOAD, +1), (TOE_R, +1)),
    ("wet", ""): ((TC, +1), (ARB_R, -1), (WING, +1), (SPRING_R, -1), (SPRING_F, -1), (ARB_F, -1), (HEIGHT_F, +1), (DUCT_F, +1), (CUT, +1)),
}
# for these problems the source is another one, or the effect is known only as a rule of thumb
_WET = {(TC, +1), (ARB_R, -1), (WING, +1), (SPRING_R, -1), (SPRING_F, -1), (ARB_F, -1), (HEIGHT_F, +1), (DUCT_F, +1)}
_LOOSE = {"wet": {(CUT, +1)}, "rear_hotter": {(TOE_R, -1)}, "lock_inner": {(ARB_F, -1)}, "long": {(WING, +1), (BIAS, +1)}, "wear_front": {(ARB_F, -1), (BIAS, +1)},
          "wear_rear": {(TC, +1), (CUT, +1), (ARB_R, -1), (BIAS, -1)}}


@dataclass(frozen=True)
class Change:
    field: str
    step: int
    text: str
    why: str
    caution: str = ""             # another problem, in few corners, that this change could feed
    risk: str = ""                # what it can make worse
    source: str = RULE

    @property
    def id(self) -> tuple[str, int]:
        return self.field, self.step


def needs_phase(behaviour: str) -> bool:
    return behaviour in ("under", "over")


def _big(setup: CarSetup, field: str, step: int) -> bool:
    """Attaching or detaching an anti-roll bar is one step in the menu and a large one on track."""
    return field in (ARB_F, ARB_R) and 0 in (setup.values[field].index, setup.values[field].index + step)


def suggestions(setup: CarSetup, behaviour: str, phase: str, discarded: set[tuple[str, int]],
                labels: dict[tuple[str, int], str] | None = None, seen: list[Finding] = (),
                allowed: frozenset[tuple[str, int]] | None = None) -> list[Change]:
    """The changes for this symptom that this car can make and that were not already tried in vain or skipped, best first.

    ``seen``: the problems measured in the laps. A change that feeds an opposite, general one is left out
    when it is a sliding rear or got worse; otherwise the change comes with a warning.

    ``labels``: what the game calls each position, as far as the driver's own files for this car show it.
    """
    moves = [m for m in _RULES[(behaviour, phase if needs_phase(behaviour) else "")]
             if m not in discarded and (allowed is None or m in allowed) and setup.can_move(*m)]
    loose = _LOOSE.get(behaviour, frozenset())
    out = []
    for field, step in sorted(moves, key=lambda m: _big(setup, *m)):           # large steps last
        turn, where = _EFFECT.get((field, step), (0, ()))
        against = [f for f in seen if f.phase in where and f.behaviour == {1: "over", -1: "under"}.get(turn)]
        # extra steering that did not get worse is normal at the limit: it warns, it does not forbid
        if any(f.general and (f.behaviour == "over" or f.worse) for f in against):
            continue
        how, why, risk, source = _MOVES[field, step]
        if _big(setup, field, step):
            why += " Attaccare o staccare la barra è un cambio grande: provalo prima in prova libera."
        v = setup.values[field]
        target = (labels or {}).get((field, v.index + step)) if v.index == v.right else None
        now = f"da {v.label} a {target}" if target else f"ora {v.label}"
        out.append(Change(field, step, f"{NAMES[field]}: {how} ({now})", why,
                          f"Attenzione: {finding_title(against[0]).lower()} ({_corners(against[0].corners[:3])}). "
                          "Se peggiora lì, torna indietro." if against else "",
                          risk, RULE if (field, step) in loose else WET if behaviour == "wet" else source))
    return out


def suggest(*args, **kw) -> Change | None:
    """The first of ``suggestions``."""
    return next(iter(suggestions(*args, **kw)), None)


_PHASE = {"entry": "in ingresso", "mid": "a centro curva", "exit": "in uscita", "fast": "nelle curve veloci"}


def _corners(names: tuple[str, ...]) -> str:
    short = [n.replace("Curva ", "") for n in names]
    if all(n.startswith("Curva ") for n in names):
        return ("curva " if len(names) == 1 else "curve ") + ", ".join(short)
    return ", ".join(names)


def finding_title(f: Finding) -> str:
    name = "Sottosterzo" if f.behaviour == "under" else "Il posteriore scappa"
    if f.behaviour == "under" and not f.worse:
        name = "Possibile sottosterzo"                   # extra steering is normal at the limit
    return f"{name} {_PHASE[f.phase]}"


def finding_text(f: Finding, small: float = 0.15) -> str:
    where = f"{len(f.corners)} curve su {f.of}" if len(f.corners) > 1 else f"una curva su {f.of}"
    share = 100 * (f.amount if f.now is None else f.now)
    much = (f"al limite usi circa il {share:.0f}% di sterzo in più rispetto a quando curvi piano" if f.behaviour == "under"
            else f"controsterzi in {share:.0f} giri su 100")
    out = f"In {where} ({_corners(f.corners)}): {much}."
    if f.before is not None:
        how = "è peggiorato" if f.worse else "è migliorato" if f.before - f.now >= small else "quasi uguale"
        out += (f" Nella sessione del tuo giro migliore era il {100 * f.before:.0f}%: {how}." if f.behaviour == "under"
                else f" Nella sessione del tuo giro migliore erano {100 * f.before:.0f} su 100: {how}.")
    return out


def finding_meaning(f: Finding) -> str:
    if not f.general:
        return "Solo lì: prima guarda la guida."
    if f.worse:
        return "Può essere l'assetto."
    return "Da solo non indica un problema: conta se lo senti anche tu."


def _pct(x: float, digits: int = 0) -> str:
    return f"{100 * x:.{digits}f}%".replace(".", ",")


_WHEELS = ("l'anteriore sinistra", "l'anteriore destra", "la posteriore sinistra", "la posteriore destra")
_SHORT = ("anteriore sinistra", "anteriore destra", "posteriore sinistra", "posteriore destra")
_SMALL_RISE = 0.5                # Celsius per lap: below it the temperature has settled
_IN_LINE = 2                     # Celsius


def carcass_text(behaviour: str, stint: tuple[tuple[float, ...], ...], window: tuple[float, float] | None) -> str:
    """What the carcass did in the longest stint, for tyres that feel too hot or cold ("" for both)."""
    out = []
    if behaviour != "cold":
        top, w = max((t, i) for lap in stint for i, t in enumerate(lap))
        shown = round(top)                               # 90.1 is not "90, above 90"
        rise = stint[-1][w] - stint[-2][w] if len(stint) > 1 and top == stint[-1][w] else 0.0
        text = f"Nello stint più lungo ({len(stint)} giri) la più calda è stata {_WHEELS[w]}: carcassa a {top:.0f} °C"
        if window:
            text += (f", sopra la finestra indicativa di {window[0]:.0f}-{window[1]:.0f} °C" if shown > window[1] else
                     f", sotto la finestra indicativa di {window[0]:.0f}-{window[1]:.0f} °C" if shown < window[0] else
                     f", dentro la finestra indicativa di {window[0]:.0f}-{window[1]:.0f} °C")
        out.append(text + (f", e saliva ancora di {rise:.1f} °C a giro.".replace(".", ",", 1) if rise > _SMALL_RISE else "."))
    if behaviour != "hot" and window:
        warm = next((n for n, lap in enumerate(stint, 1) if min(lap) >= window[0]), None)
        last, w = min((t, i) for i, t in enumerate(stint[-1]))
        out.append(f"Tutte e quattro sono arrivate a {window[0]:.0f} °C al giro {warm} dello stint: prima è riscaldamento." if warm else
                   f"In {len(stint)} giri non sono arrivate tutte a {window[0]:.0f} °C: {_WHEELS[w]} ha finito a {last:.0f} °C.")
    elif behaviour == "cold":
        last, w = min((t, i) for i, t in enumerate(stint[-1]))
        out.append(f"A fine stint ({len(stint)} giri) la più fredda era {_WHEELS[w]}: carcassa a {last:.0f} °C.")
    if not window:
        out.append("Per questa categoria, o sul bagnato, non ho una temperatura di riferimento.")
    return " ".join(out)


def optimal_text(behaviour: str, stint: tuple[tuple[float, ...], ...], best: tuple[float, ...], band: float) -> str:
    """The carcass against the optimal temperature LMU publishes for these tyres ("" for both hot and cold)."""
    said = lambda t, w: f"{t:.0f} °C, " + (
        "in linea con l'ottimale" if abs(round(t) - round(best[w])) <= _IN_LINE else
        f"{abs(round(t) - round(best[w]))} °C {'sopra' if t > best[w] else 'sotto'} l'ottimale")
    values = " davanti e ".join(f"{x:.0f}" for x in (best[0], best[2])) + " dietro" if best[0] != best[2] else f"{best[0]:.0f}"
    out = [f"Temperatura ottimale di queste gomme secondo LMU: {values} °C."]
    if behaviour != "cold":
        _, t, w = max((t - best[i], t, i) for lap in stint for i, t in enumerate(lap))
        rise = stint[-1][w] - stint[-2][w] if len(stint) > 1 and t == stint[-1][w] else 0.0
        out.append(f"Nello stint più lungo ({len(stint)} giri) la più calda è stata {_WHEELS[w]}: carcassa a {said(t, w)}"
                   + (f", e saliva ancora di {rise:.1f} °C a giro.".replace(".", ",", 1) if rise > _SMALL_RISE else "."))
    if behaviour != "hot":
        gap, t, w = min((t - best[i], t, i) for i, t in enumerate(stint[-1]))
        out.append(f"A fine stint la più fredda era {_WHEELS[w]}: {said(t, w)}." if gap < -band else
                   f"A fine stint nessuna era più di {band:.0f} °C sotto l'ottimale.")
    return " ".join(out)


def balance_text(b: HeatBalance, axle_c: float) -> str:
    """Front against rear is the setup's; left against right is mostly the track's."""
    d = b.front - b.rear
    out = [f"Equilibrio all'ultimo giro: davanti {b.front:.0f} °C, dietro {b.rear:.0f} °C, " + (
        "abbastanza vicine." if abs(d) < axle_c else f"{'davanti' if d > 0 else 'dietro'} {abs(d):.0f} °C in più.")]
    sides = [f"{where} la {'sinistra' if x > 0 else 'destra'} ha {abs(x):.0f} °C in più"
             for where, x in (("davanti", b.left_front), ("dietro", b.left_rear)) if abs(x) >= axle_c]
    if sides:
        text = " e ".join(sides)
        out.append(text[0].upper() + text[1:] + ": di solito dipende dalle curve della pista, non cercare di annullarlo con l'assetto.")
    if b.settles_at is not None:
        out.append(f"Stima: {_WHEELS[b.wheel]} può fermarsi intorno a {b.settles_at:.0f} °C. Confermalo con uno stint lungo.")
    return " ".join(out)


def heat_text(change: tuple[float, ...], noise: float) -> str:
    """What a setup change did to the tyres of each axle."""
    said = []
    for where, x in (("davanti", (change[0] + change[1]) / 2), ("dietro", (change[2] + change[3]) / 2)):
        said.append(f"{where} quasi uguali" if abs(x) < noise else f"{where} {abs(x):.0f} °C in {'più' if x > 0 else 'meno'}")
    return "Gomme: " + ", ".join(said) + "."


def own_text(own: OwnWindow) -> str:
    """The carcass in the driver's own fastest laps: measured on this car, but not proof of what is best."""
    wheels = ", ".join(f"{name} {_span(lo, hi)}" for name, (lo, hi) in zip(_SHORT, own.wheels))
    return (f"Nei tuoi {own.laps} giri più veloci la carcassa era: {wheels}. Vale per quest'auto, questa pista e queste gomme; "
            "non dice se con altre temperature andresti ancora più forte.")


def _span(lo: float, hi: float) -> str:
    return f"{lo:.0f} °C" if round(lo) == round(hi) else f"{lo:.0f}-{hi:.0f} °C"


def _facts(behaviour: str, f: Facts | None, small_wear: float, window: tuple[float, float] | None, axle_c: float, band: float) -> tuple[str, bool]:
    trust = "Questo non lo misuro dai tuoi giri: mi fido di quello che senti.", True
    if f is None:
        return trust
    again = " Da solo non dice se è troppo: riguardalo dopo la modifica."
    if behaviour in ("lock_front", "lock_rear", "lock_inner", "unstable", "long") and f.abs_share is not None:
        return f"Nell'ultima sessione l'ABS è intervenuto nel {_pct(f.abs_share)} del tempo in cui frenavi forte.{again}", True
    if behaviour in ("spin", "tc_cuts") and f.tc_share is not None:
        return f"Nell'ultima sessione il controllo di trazione è intervenuto nel {_pct(f.tc_share)} del tempo in cui acceleravi nel lento.{again}", True
    if behaviour in ("hot", "cold") and f.carcass:
        return (optimal_text(behaviour, f.carcass, f.optimal, band) if f.optimal else carcass_text(behaviour, f.carcass, window)) + (" " + own_text(f.own) if f.own else ""), True          # the window is indicative: it informs, it does not forbid
    if behaviour in ("front_hotter", "rear_hotter") and f.balance is not None:
        d = (f.balance.front - f.balance.rear) * (1 if behaviour == "front_hotter" else -1)
        text = f"Nell'ultimo giro dello stint più lungo: davanti {f.balance.front:.0f} °C, dietro {f.balance.rear:.0f} °C. "
        if d >= axle_c:
            return text + "La differenza c'è: ha senso provare.", True
        return text + ("È il contrario di quello che senti." if d <= -axle_c else "Sono abbastanza vicine: non cambierei l'assetto per questo."), False
    if behaviour in ("wear_front", "wear_rear") and f.wear is not None:
        front, rear = f.wear
        text = f"Nell'ultima sessione hai consumato a giro {_pct(front, 2)} davanti e {_pct(rear, 2)} dietro."
        a, b = (front, rear) if behaviour == "wear_front" else (rear, front)
        if b > a * (1 + small_wear):
            return text + " È il contrario di quello che senti: non cambierei l'assetto per questo.", False
        return text + ("" if a > b * (1 + small_wear) else " Sono quasi uguali."), True
    if behaviour == "bottoms" and f.lowest is not None:
        return (f"Nell'ultima sessione l'auto è scesa al minimo a {1000 * f.lowest[0]:.0f} mm davanti e {1000 * f.lowest[1]:.0f} mm dietro. "
                "Se senti il colpo solo su un cordolo, prova prima a evitarlo."), True
    return trust


def judgement(behaviour: str, phase: str, measured: bool, seen: list[Finding], facts: Facts | None = None,
              small_wear: float = 0.1, window: tuple[float, float] | None = None,
              axle_c: float = 8.0, band: float = 10.0) -> tuple[str, bool]:
    """(what the laps say about this symptom, whether a setup change makes sense)."""
    if not needs_phase(behaviour):
        return _facts(behaviour, facts, small_wear, window, axle_c, band)
    if not measured:
        return ("Nei giri dell'ultima sessione non riesco a misurarlo (pochi giri, o pista bagnata): "
                "mi fido di quello che senti."), True
    f = next((f for f in seen if (f.behaviour, f.phase) == (behaviour, phase)), None)
    if f is None:
        return "Nei tuoi giri non lo vedo ripetersi. Non cambierei l'assetto per questo.", False
    if not f.general:
        return (finding_text(f) + " Non succede nelle altre, quindi è più probabile che dipenda da traiettoria, cordolo "
                "o velocità d'ingresso lì. Non cambierei l'assetto per questo: guarda quella curva in Analisi."), False
    return "Lo vedo anche nei tuoi giri. " + finding_text(f), True


def effect_text(effect: list[tuple[str, float, float]], small: float) -> str:
    """How the extra steering moved with a change, phase by phase."""
    out = []
    for phase, a, b in effect:
        word = "quasi uguale" if abs(b - a) < small else "meno sottosterzo" if b < a else "più sottosterzo"
        out.append(f"{_PHASE[phase].capitalize()}: {word} (sterzo in più da {100 * a:.0f}% a {100 * b:.0f}%)")
    return "\n".join(out)


def changes_text(diffs: list[Difference]) -> str:
    return "\n".join(d.as_text() for d in diffs)


GRIP = ("verde (nessuna gomma)", "basso", "medio", "alto", "saturo")


_TRACK = {"grip": "grip", "temp": "asfalto", "wet": "acqua in pista", "rain": "pioggia"}


def _amount(field: str, v: float) -> str:
    return GRIP[int(v)] if field == "grip" else f"{v:.0f} °C" if field == "temp" else f"{100 * v:.0f}%"


def _part(field: str, t: dict) -> str:
    return f"{_TRACK[field]} {_amount(field, t[field])}"


def track_text(t: dict) -> str:
    """``grip alto, asfalto 36 °C, asciutta``; what was not recorded is said."""
    if not t:
        return "condizioni non registrate"
    out = [_part("grip", t) if t.get("grip") is not None else "grip non registrato"]
    if t.get("temp") is not None:
        out.append(_part("temp", t))
    if t.get("air") is not None:
        out.append(f"aria {t['air']:.0f} °C")
    out += [_part(k, t) for k in ("wet", "rain") if t.get(k, 0) >= 0.005]
    if "wet" in t and t["wet"] < 0.005:
        out.append("pista asciutta")
    return ", ".join(out)


def track_change(before: dict, after: dict, cfg: dict) -> str:
    parts = [f"{_TRACK[k]} da {_amount(k, before[k])} a {_amount(k, after[k])}" for k in track.differs(before, after, cfg)]
    return f" ({'; '.join(parts)})" if parts else ""


UNSURE = " Attenzione: in una delle due sessioni il grip non è registrato, quindi la differenza può venire dalla pista."


def best_text(b, cfg: dict) -> str:
    out = _best_text(b)
    if b.track_changed:
        out += (f" La pista è cambiata{track_change(b.track, b.now, cfg)}: i due assetti non si possono confrontare, "
                "e quello del record può non andare bene adesso.")
    elif b.since and b.since.changes and b.since.verdict.unsure:
        out += UNSURE
    return out


def _best_text(b) -> str:
    """The latest session against the setup of the best lap (a ``BestLap``)."""
    if b.setup is None:
        where = "sopra" if b.is_last else "sotto"        # the latest session is corrected in the card above
        return f"Quella sessione è stata registrata senza l'assetto. Se ricordi quale file usavi, sceglilo qui {where}."
    if b.is_last:
        return "L'hai fatto nell'ultima sessione: questi valori sono il tuo punto di partenza."
    if b.since is None:
        return "Non so quale assetto hai usato nell'ultima sessione: sceglilo qui sopra e te lo confronto."
    if not b.since.changes:
        return "Nell'ultima sessione hai usato lo stesso assetto."
    v, n = b.since.verdict, len(b.since.changes)
    s = lambda x: f"{abs(x):.2f} s".replace(".", ",")
    out = f"Da allora {'è cambiata una regolazione' if n == 1 else f'sono cambiate {n} regolazioni'}. "
    if v.kind == "track":
        return out.strip() if b.track_changed else out + "La pista è cambiata troppo per confrontarli."
    if v.kind in ("no_base", "waiting"):
        return out + "Per dire quale assetto è meglio servono almeno 3 giri validi con entrambi."
    if v.kind == "fuel":
        return out + "La benzina era troppo diversa per dire quale è meglio."
    if v.kind == "unclear":
        return out + "Sul giro tipico non c'è una differenza chiara."
    if v.kind == "better":
        return out + f"Sul giro tipico adesso sei {s(v.change_s)} più veloce: il record era un giro isolato, tieni l'assetto di adesso."
    return out + f"Sul giro tipico adesso sei {s(v.change_s)} più lento: ti conviene ripartire dall'assetto del giro migliore."


def verdict_text(v, cfg: dict | None = None) -> str:
    text = _verdict_text(v)
    if v.kind == "track" and cfg:
        text = text.replace("cambiata", "cambiata" + track_change(v.before, v.after, cfg), 1)
    return text + (UNSURE if v.unsure and v.kind in ("better", "worse", "unclear") else "")


def _verdict_text(v) -> str:
    s = lambda x: f"{abs(x):.2f} s".replace(".", ",")
    if v.kind == "waiting":
        return f"Guida qualche giro valido con la modifica: finora sono {v.laps}, ne servono almeno 3."
    if v.kind == "no_base":
        return "Non confrontabile: prima della modifica avevi troppo pochi giri validi."
    if v.kind == "track":
        return "Non confrontabile: la pista è cambiata. Riprova la modifica con condizioni simili."
    if v.kind == "fuel":
        return "Non confrontabile: hai guidato con un carico di benzina troppo diverso da prima."
    if v.kind == "unclear":
        return f"Nessuna differenza chiara: conta solo oltre {s(v.noise_s)}. Tienila se l'auto ti piace di più."
    word = "più veloce" if v.kind == "better" else "più lento"
    end = "Tienila." if v.kind == "better" else "Torna al valore di prima."
    return f"Giro tipico {s(v.change_s)} {word}. {end}"
