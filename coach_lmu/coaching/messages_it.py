"""Italian texts of the coach. Every user-facing coaching sentence lives here.

Rules (brief §4): one change per corner, a concrete action with a number.
``long`` is for the report and for straights; ``short`` fits the HUD.
"""

from __future__ import annotations

from coach_lmu.coaching.kinds import AdviceKind as K
from coach_lmu.core.causes import Cause, CauseKind as C


def advice_texts(kind: K, name: str, amount: float, target: float | None, current: float | None,
                 estimate: bool = False) -> tuple[str, str]:
    n = f"{amount:.0f}"
    if kind is K.BRAKE_CONSISTENCY:
        return (f"{name}: rendi costante la staccata. Oggi varia di ±{current:.0f} m: scegli un riferimento "
                f"fisso a bordo pista e stacca sempre lì.",
                f"{name}: staccata sempre nello stesso punto")
    if kind is K.BRAKE_LATER:
        if estimate:
            return (f"{name}: stacca {n} m più tardi (stima: in questa curva hai già frenato più forte di così).",
                    f"{name}: stacca {n} m dopo (stima)")
        return (f"{name}: stacca {n} m più tardi, come nel tuo giro migliore.", f"{name}: stacca {n} m dopo")
    if kind is K.BRAKE_EARLIER:
        return (f"{name}: stacca {n} m prima: arrivi lungo e perdi tempo a centro curva.",
                f"{name}: stacca {n} m prima")
    if kind is K.BRAKE_PRESSURE:
        return (f"{name}: frena più forte all'inizio, fino al {target * 100:.0f}% (oggi {current * 100:.0f}%).",
                f"{name}: freno al {target * 100:.0f}%")
    if kind is K.VMIN:
        return (f"{name}: tieni {n} km/h in più a centro curva ({target:.0f} km/h).",
                f"{name}: +{n} km/h a centro curva")
    if kind is K.THROTTLE_ON:
        return (f"{name}: torna sul gas {n} m prima.", f"{name}: gas {n} m prima")
    if kind is K.FULL_THROTTLE:
        return (f"{name}: arriva a gas pieno {n} m prima.", f"{name}: gas pieno {n} m prima")
    raise ValueError(kind)


def rival_text(text: str, kind: K, theirs: float | None, yours: float | None) -> str:
    """The same advice when the reference is a faster driver: the step is yours, the comparison is theirs."""
    if theirs is None or yours is None:
        return text
    gap = abs(theirs - yours)
    if kind is K.BRAKE_LATER:
        return text.replace(", come nel tuo giro migliore.", f": il più veloce stacca {gap:.0f} m dopo di te.")
    if kind is K.BRAKE_EARLIER:
        if yours - theirs < 1.0:            # brakes at the same point, but carries too much speed
            return text
        return text.split(": arrivi lungo")[0] + f": il più veloce stacca {gap:.0f} m prima di te."
    if kind is K.VMIN:
        return f"{text} Il più veloce passa a {theirs:.0f} km/h."
    if kind in (K.THROTTLE_ON, K.FULL_THROTTLE):
        return f"{text} Il più veloce lo fa {gap:.0f} m prima di te."
    return text


def cause_text(c: Cause) -> str:
    """Why the time is lost in a corner: where it is born, how much, what differs from the reference lap."""
    if c.kind is C.MISTAKES:
        n = f"un errore in 1 giro su {c.laps}" if c.mistakes == 1 else f"errori in {c.mistakes} giri su {c.laps}"
        rest = "sei vicino al riferimento" if c.rest_s < 0.02 else f"perdi {c.rest_s:.2f} s".replace(".", ",")
        return f"Il tempo lo perdi soprattutto per {n}: negli altri {rest}."
    lost, a = f"{c.loss_s:.2f} s".replace(".", ","), f"{c.amount:.0f}"
    slower = c.apex_dv_kmh <= -1.0
    at_apex = f"{abs(c.apex_dv_kmh):.0f} km/h in {'meno' if slower else 'più'}"
    if c.kind is C.PREVIOUS:
        text = f"Perdi {lost} perché arrivi già più piano di {a} km/h: nasce all'uscita della curva precedente."
    elif c.kind is C.EARLY_BRAKE:
        text = f"Perdi {lost} in ingresso: freni {a} m prima del riferimento"
        text += f" e arrivi a centro curva con {at_apex}." if slower else "."
    elif c.kind is C.EARLY_LIFT:
        text = f"Perdi {lost} in ingresso: alzi il piede dal gas prima del riferimento."
    elif c.kind is C.SOFT_BRAKE:
        text = f"Perdi {lost} in ingresso: freni con {a} punti di pressione in meno del riferimento."
    elif c.kind is C.OVER_SLOW:
        text = f"Perdi {lost} perché rallenti troppo: {a} km/h in meno a centro curva, che paghi anche in uscita."
    elif c.kind is C.TOO_FAST_IN:
        why = f"arrivi a centro curva con {at_apex}" if c.apex_dv_kmh >= 1.0 else "freni più tardi del riferimento"
        text = f"Perdi {lost} in uscita, ma nasce in ingresso: {why} e riapri il gas {a} m dopo."
    elif c.kind is C.LATE_THROTTLE:
        text = f"Perdi {lost} in uscita: riapri il gas {a} m dopo il riferimento."
    elif c.kind is C.SLOW_THROTTLE:
        text = f"Perdi {lost} in uscita: arrivi a gas pieno {a} m dopo il riferimento."
    elif c.kind is C.STRAIGHT:
        text = (f"Perdi {lost} sul rettilineo dopo la curva, già a gas pieno: può essere scia, benzina o assetto, "
                f"non la tua guida in curva.")
    elif c.kind is C.ENTRY_OTHER:
        text = f"Perdi {lost} in ingresso, ma freno e velocità sono simili al riferimento: guarda la traiettoria."
    else:
        text = f"Perdi {lost} in uscita, ma il gas è simile al riferimento: guarda la traiettoria."
    if c.mistakes:
        text += " (Un giro con un errore non è contato.)" if c.mistakes == 1 else f" ({c.mistakes} giri con un errore non sono contati.)"
    return text


def cause_proof(c: Cause) -> str:
    """How often it happens and where the time goes: what makes the explanation believable, or not."""
    if c.kind is C.MISTAKES or not c.clean:
        return ""
    names = {"previous": "dalla curva prima", "entry": "in ingresso", "exit": "in uscita"}
    parts = [f"{abs(s):.2f} s {names[o]}{' guadagnati' if s < 0 else ''}".replace(".", ",")
             for o, s in c.shares if abs(s) >= 0.005]
    where = f" In media: {'; '.join(parts)}." if len(parts) > 1 else ""        # one alone is already in the explanation
    return f"Succede in {c.seen} giri su {c.clean}.{where}"


def exercise_text(kind: K, name: str, amount: float, target: float | None, current: float | None,
                  estimate: bool = False, braking: bool = True) -> str:
    """``braking``: the reference lap brakes in this corner (else the Vmin drill is about the lift)."""
    n = f"{amount:.0f}"
    if kind is K.BRAKE_CONSISTENCY:
        return (f"5 giri con lo stesso riferimento visivo per la staccata (cartello, "
                f"cordolo, segno sull'asfalto), senza cercare il tempo. Obiettivo: variazione sotto ±8 m "
                f"(oggi ±{current:.0f} m).")
    if kind in (K.BRAKE_LATER, K.BRAKE_EARLIER):
        verso = "più tardi" if kind is K.BRAKE_LATER else "prima"
        extra = " È una stima: se arrivi lungo, torna indietro di 2 m." if estimate else ""
        return (f"Per 3 giri stacca {n} m {verso} del solito, "
                f"controllando che la velocità a centro curva non cali.{extra}")
    if kind is K.BRAKE_PRESSURE:
        return (f"5 giri con un attacco del freno deciso, arrivando al "
                f"{target * 100:.0f}% nei primi metri, poi rilascia progressivamente verso l'apice.")
    if kind is K.VMIN:
        how = ("rilasciando il freno più dolcemente verso l'apice" if braking
               else "alzando meno il piede dal gas in ingresso")
        return f"5 giri {how}, per portare {target:.0f} km/h a centro curva (oggi {current:.0f})."
    if kind is K.THROTTLE_ON:
        return (f"5 giri tornando sul gas {n} m prima, in modo progressivo; "
                f"se la macchina allarga, riduci a metà.")
    if kind is K.FULL_THROTTLE:
        return (f"5 giri cercando il gas pieno {n} m prima, aprendo lo sterzo "
                f"mentre acceleri.")
    raise ValueError(kind)


def reinforcement_text(kind: K, name: str, improvement: float) -> str:
    v = f"{improvement:.0f}"
    if kind is K.BRAKE_CONSISTENCY:
        return f"{name}: ottimo, la staccata è più costante (±{v} m in meno della volta scorsa)."
    if kind is K.BRAKE_LATER:
        return f"{name}: bravo, ora stacchi {v} m più tardi della volta scorsa."
    if kind is K.BRAKE_EARLIER:
        return f"{name}: bravo, ora stacchi {v} m prima e non arrivi più lungo."
    if kind is K.BRAKE_PRESSURE:
        return f"{name}: bravo, il freno arriva più in alto (+{v} punti)."
    if kind is K.VMIN:
        return f"{name}: ottimo, porti {v} km/h in più a centro curva."
    if kind is K.THROTTLE_ON:
        return f"{name}: bravo, torni sul gas {v} m prima."
    if kind is K.FULL_THROTTLE:
        return f"{name}: bravo, arrivi a gas pieno {v} m prima."
    raise ValueError(kind)


NOT_ENOUGH_LAPS = ("Servono almeno {n} giri validi con questa auto, pista e condizioni per i consigli: "
                   "ne hai {have}.")
NO_ADVICE = "Nessuna correzione: in questa curva sei già vicino al tuo meglio."
NO_CLEAR_CAUSE = ("Qui perdi tempo, ma staccata, freno, velocità minima e gas sono vicini al tuo giro migliore: "
                  "guarda nell'analisi il delta e la traiettoria di questa curva e prova a imitare il giro migliore.")
CAUSE_EXERCISES = {
    C.MISTAKES: "5 giri puliti di fila in questa curva, senza cercare il tempo: conta non sbagliare.",
    C.PREVIOUS: "Cura l'uscita della curva precedente: è lì che nasce questa perdita.",
    C.STRAIGHT: "Niente da allenare qui: ricontrolla dopo qualche giro da solo e con benzina simile.",
}
NO_CLEAR_CAUSE_RIVAL = NO_CLEAR_CAUSE.replace("al tuo giro migliore", "a quelli del più veloce").replace(
    "il giro migliore", "la sua linea")
NO_ADVICE_ANY = "Nessuna correzione: in tutte le curve sei già vicino al tuo meglio."


# --------------------------------------------------------------------------- live (spoken)


def live_praise(name: str) -> str:
    return f"{name}: bravo, così."


def after_corner(kind: K, name: str, target: float | None, brake_point: float | None, brake_diff_m: float | None,
                 brake_peak: float | None, vmin_kmh: float, throttle_on: float | None, min_miss: float = 2.0) -> str | None:
    """How the thing being worked on went, when its target was not met. None: nothing measured, or nothing to add."""
    def metres(x: float) -> str:
        return f"{x:.0f} metri"

    miss = None
    if kind is K.BRAKE_CONSISTENCY:
        if brake_diff_m is None or abs(brake_diff_m) < min_miss:
            return None
        return f"{name}: staccata {metres(abs(brake_diff_m))} {'prima' if brake_diff_m < 0 else 'dopo'}."
    if target is None:
        return None
    if kind in (K.BRAKE_LATER, K.BRAKE_EARLIER) and brake_point is not None:
        miss, words = (target - brake_point, "ancora {} presto") if kind is K.BRAKE_LATER else (brake_point - target, "ancora {} tardi")
    elif kind is K.THROTTLE_ON and throttle_on is not None:
        miss, words = throttle_on - target, "gas ancora {} tardi"
    elif kind is K.VMIN and target - vmin_kmh >= min_miss:
        return f"{name}: mancano {target - vmin_kmh:.0f} all'apice."
    elif kind is K.BRAKE_PRESSURE and brake_peak is not None and brake_peak < target:
        return f"{name}: freno al {brake_peak * 100:.0f}, cerca {target * 100:.0f}."
    if miss is None or miss < min_miss:
        return None
    return f"{name}: {words.format(metres(miss))}."


def flash_speech(name: str, brake_diff_m: float | None, vmin_diff_kmh: float) -> str:
    """Post-corner outcome read aloud (audio-only mode), with units spelled out."""
    parts = [name]
    if brake_diff_m is not None:
        if abs(brake_diff_m) < 1.0:
            parts.append("staccata giusta")
        else:
            parts.append(f"staccata {abs(brake_diff_m):.0f} metri {'prima' if brake_diff_m < 0 else 'dopo'}")
    v = round(vmin_diff_kmh)
    if v == 0:
        parts.append("velocità giusta")
    else:
        parts.append(f"velocità {'più' if v > 0 else 'meno'} {abs(v)}")
    return ", ".join(parts) + "."


def speakable(short: str) -> str:
    """HUD short text -> a sentence short enough for a straight ("+5 km/h a centro curva" -> "più 5 all'apice")."""
    import re
    text = re.sub(r"\+(\d+) km/h a centro curva", r"più \1 all'apice", short)
    text = re.sub(r"(\d+) km/h", r"\1 chilometri orari", text)
    text = re.sub(r"(\d+) m\b", r"\1 metri", text)
    text = re.sub(r"(\d+)%", r"\1 per cento", text)
    return text.replace(" (stima)", ", stima") + "."


_CUES = {
    K.BRAKE_LATER: "più tardi",
    K.BRAKE_EARLIER: "prima",
    K.BRAKE_CONSISTENCY: "stesso punto",
    K.BRAKE_PRESSURE: "freno deciso",
    K.VMIN: "più velocità",
    K.THROTTLE_ON: "gas prima",
    K.FULL_THROTTLE: "gas pieno prima",
}


def cue(kind: K) -> str:
    """Two or three words just before a corner: a reminder of the advice already given in full."""
    return _CUES[kind]


def all_cues() -> list[str]:
    return list(_CUES.values())


def side_calls() -> list[str]:
    """Said the moment a car is alongside: prepared in advance like the cues."""
    return [side(frozenset(s)) for s in (("left",), ("right",), ("left", "right"))] + [SIDE_CLEAR]


FOCUS_LABELS = {"auto": "Automatico", "braking": "Frenata", "vmin": "Velocità in curva", "exit": "Uscita e gas",
                "consistency": "Costanza"}


def focus_text(focus: str) -> str:
    return ", ".join(FOCUS_LABELS[f] for f in focus.split(",") if f in FOCUS_LABELS)


FOCUS_EMPTY = "nessun consiglio su «{focus}»: uso l'automatico"


# -- race and traffic --------------------------------------------------------------
SIDE_CLEAR = "libero"
_CLASS_NAMES = {"hyper": "Hypercar", "lmp2": "LMP2", "lmp3": "LMP3", "gt3": "GT3", "lmgt3": "GT3", "gte": "GTE"}


def class_name(raw: str) -> str:
    """"LMP2_ELMS" -> "LMP2"; an unknown class keeps the game's name."""
    return _CLASS_NAMES.get(raw.split("_")[0].split(" ")[0].lower(), raw)


def faster_class(raw: str, gap_s: float) -> str:
    n = max(1, round(gap_s))
    return f"{class_name(raw)} dietro, {'un secondo' if n == 1 else f'{n} secondi'}"


def side(sides: frozenset[str]) -> str:
    return "auto ai due lati" if len(sides) == 2 else f"auto a {'sinistra' if 'left' in sides else 'destra'}"


def fuel_laps(laps: int, energy: bool) -> str:
    what = "Energia" if energy else "Carburante"
    if laps < 1:
        return f"{what} finito: rientra in questo giro."
    return f"{what} per {'un giro' if laps == 1 else f'{laps} giri'}."
