"""From what the driver feels to one change of *this* setup (ADR-0018). Pure. Italian text.

Which setting to touch is general vehicle dynamics; whether the car has it, its value and its limits
come from the driver's own file. The lap times decide.
"""

from __future__ import annotations

from dataclasses import dataclass

from coach_lmu.core import track
from coach_lmu.core.balance import Finding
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

# more (+1) or less (-1) rotation, and where: a change must not feed another problem seen in the laps
_ALL = ("entry", "mid", "exit", "fast")
_EFFECT: dict[tuple[str, int], tuple[int, tuple[str, ...]]] = {
    (BIAS, +1): (+1, ("entry",)), (BIAS, -1): (-1, ("entry",)),
    (ABS, -1): (+1, ("entry",)), (ABS, +1): (-1, ("entry",)),
    (TC, -1): (+1, ("exit",)), (TC, +1): (-1, ("exit",)),
    (CUT, -1): (+1, ("exit",)), (CUT, +1): (-1, ("exit",)),
    (SLIP, -1): (+1, ("exit",)), (SLIP, +1): (-1, ("exit",)),
    (ARB_F, -1): (+1, _ALL), (ARB_F, +1): (-1, _ALL),
    (ARB_R, +1): (+1, _ALL), (ARB_R, -1): (-1, _ALL),
    (TOE_R, +1): (-1, _ALL),
    (WING, -1): (+1, ("fast",)), (WING, +1): (-1, ("fast",)),
    (PRELOAD, -1): (+1, ("entry",)), (PRELOAD, +1): (-1, ("entry",)),
    ("FRONT.Spring", -1): (+1, ("mid", "fast")), ("REAR.Spring", -1): (-1, ("mid", "exit", "fast")),
    ("REAR.RideHeight", +1): (+1, ("entry", "fast")), ("REAR.RideHeight", -1): (-1, ("entry", "fast")),
    ("FRONT.SlowBump", -1): (+1, ("entry",)),
}

# Direction confirmed by a source on LMU, or by the game's own text (ADR-0022). The engineer proposes only these.
CONFIRMED = frozenset(m for m in _MOVES if m[0] in (BIAS, ABS, TC, CUT, SLIP, ARB_F, ARB_R, "REAR.RideHeight"))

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
    caution: str = ""             # another problem, in few corners, that this change could feed

    @property
    def id(self) -> tuple[str, int]:
        return self.field, self.step


def needs_phase(behaviour: str) -> bool:
    return behaviour in ("under", "over")


def _big(setup: CarSetup, field: str, step: int) -> bool:
    """Attaching or detaching an anti-roll bar is one step in the menu and a large one on track."""
    return field in (ARB_F, ARB_R) and 0 in (setup.values[field].index, setup.values[field].index + step)


def suggest(setup: CarSetup, behaviour: str, phase: str, discarded: set[tuple[str, int]],
            labels: dict[tuple[str, int], str] | None = None, seen: list[Finding] = (),
            allowed: frozenset[tuple[str, int]] | None = None) -> Change | None:
    """The first change for this symptom that this car can make and that was not already tried in vain or skipped.

    ``seen``: the problems measured in the laps. A change that feeds an opposite, general one is left out
    when it is a sliding rear or got worse; otherwise the change comes with a warning.

    ``labels``: what the game calls each position, as far as the driver's own files for this car show it.
    """
    moves = [m for m in _RULES[(behaviour, phase if needs_phase(behaviour) else "")]
             if m not in discarded and (allowed is None or m in allowed) and setup.can_move(*m)]
    for field, step in sorted(moves, key=lambda m: _big(setup, *m)):           # large steps last
        turn, where = _EFFECT.get((field, step), (0, ()))
        against = [f for f in seen if f.phase in where and f.behaviour == {1: "over", -1: "under"}.get(turn)]
        # extra steering that did not get worse is normal at the limit: it warns, it does not forbid
        if any(f.general and (f.behaviour == "over" or f.worse) for f in against):
            continue
        how, why = _MOVES[field, step]
        if _big(setup, field, step):
            why += " Attaccare o staccare la barra è un cambio grande: provalo prima in prova libera."
        v = setup.values[field]
        target = (labels or {}).get((field, v.index + step)) if v.index == v.right else None
        now = f"da {v.label} a {target}" if target else f"ora {v.label}"
        return Change(field, step, f"{NAMES[field]}: {how} ({now})", why,
                      f"Attenzione: {finding_title(against[0]).lower()} ({_corners(against[0].corners[:3])}). "
                      "Se peggiora lì, torna indietro." if against else "")
    return None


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


def judgement(behaviour: str, phase: str, measured: bool, seen: list[Finding]) -> tuple[str, bool]:
    """(what the laps say about this symptom, whether a setup change makes sense)."""
    if not needs_phase(behaviour):
        return "Questo non lo misuro dai tuoi giri: mi fido di quello che senti.", True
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
