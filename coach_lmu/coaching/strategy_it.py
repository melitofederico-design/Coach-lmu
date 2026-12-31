"""Italian texts of the endurance plan."""

from __future__ import annotations

import re

from coach_lmu.core.lico import Measured
from coach_lmu.core.pitstop import Stops
from coach_lmu.core.rain import Tyres
from coach_lmu.core.strategy import LicoAdvice, Plan, Race, RainPlan


def num(v: float, digits: int = 1) -> str:
    return f"{v:.{digits}f}".replace(".", ",")


def laptime(s: float) -> str:
    s = round(s, 1)                                          # 119.96 is 2:00,0 and not 1:60,0
    return f"{int(s // 60)}:{s % 60:04.1f}".replace(".", ",")


def seconds(text: str) -> float | None:
    """"1:26,3", "1.26.3" or "86,3" -> 86.3; None: not a lap time."""
    m = re.fullmatch(r"\s*(?:(\d{1,2})\s*[:.,]\s*(\d{1,2})(?:[.,](\d{1,3}))?|(\d{1,3})(?:[.,](\d{1,3}))?)\s*s?\s*", text)
    if m is None:
        return None
    if m[4] is not None:
        return float(f"{m[4]}.{m[5] or 0}")
    if ":" not in text and m[3] is None:                     # "86,3" is seconds, not 86 minutes
        return float(f"{m[1]}.{m[2]}")
    return int(m[1]) * 60 + float(f"{m[2]}.{m[3] or 0}") if int(m[2]) < 60 else None


def stops(n: int) -> str:
    return "nessuna sosta" if n == 0 else "1 sosta" if n == 1 else f"{n} soste"


def clock(seconds: float, start: str = "") -> str:
    """Race time, or the time of the day when the start is known."""
    m = round(seconds / 60)
    try:
        h0, m0 = (int(x) for x in start.strip().replace(".", ":").split(":"))
        m += h0 * 60 + m0
        return f"{m // 60 % 24:02d}:{m % 60:02d}"
    except ValueError:
        return f"{m // 60}h{m % 60:02d}"


def headline(r: Race, p: Plan) -> str:
    return f"{p.laps} giri, {stops(p.stops)}, stint fino a {r.stint_laps} giri ({num(r.stint_laps * r.lap_s / 60, 0)} minuti)"


def title(p: Plan, a: LicoAdvice) -> str:
    """The one thing to know."""
    if a.kind == "yes":
        return f"Fai lico: {stops(a.stops - 1)} invece di {a.stops}"
    return f"{p.laps} giri, {stops(p.stops)}"


def band(name: str, p: Plan) -> str:
    return f"{name}: {p.laps} giri, {stops(p.stops)}"


def stint_text(r: Race) -> str:
    return f"Uno stint dura fino a {r.stint_laps} giri ({num(r.stint_laps * r.lap_s / 60, 0)} minuti)."


def limit_text(r: Race) -> str:
    if r.energy_pct <= 0:
        return "A decidere la durata dello stint è la benzina."
    fuel, energy = r.tank_l / r.fuel_l, 100 / r.energy_pct
    a, b = ("l'energia virtuale", "la benzina") if r.energy_limits else ("la benzina", "l'energia virtuale")
    return f"Finisce prima {a}: dura {num(min(fuel, energy))} giri, {b} {num(max(fuel, energy))}."


def lico_text(r: Race, a: LicoAdvice, measured: bool) -> tuple[str, str]:
    """(verdict, why)"""
    guess = "" if measured else " Risparmio e costo del lico sono valori d'esempio: misurali in pista prima di decidere."
    if a.kind == "no_stops":
        return "Lico inutile", "Arrivi in fondo senza soste: risparmiare non ti dà niente."
    goal = f"{num(a.fuel_l, 2)} l" + (f" e {num(a.energy_pct, 2)}% di energia" if r.energy_pct > 0 else "") + " a giro"
    less = f"Per togliere una sosta (da {a.stops} a {a.stops - 1}) devi consumare in media il {num(a.need * 100)}% in meno: {goal}."
    if a.kind == "too_far":
        return "Lico: no", (f"{less} Con il lico arrivi al {num(r.lico_save_pct)}%: non basta, quindi le soste restano "
                            f"{a.stops} e perderesti solo tempo. Spingi." + guess)
    how = f"Basta farlo in {a.laps_with} giri su {a.laps}." if a.laps_with < a.laps else "Devi farlo in tutti i giri."
    if a.kind == "yes":
        return "Lico: sì", (f"{less} {how} Guadagni circa {num(a.gain_s, 0)} s in tutta la gara. Conviene finché un giro "
                            f"con il lico ti costa meno di {num(a.break_even_s, 2)} s." + guess)
    return "Lico: no", (f"{less} {how} Ma a {num(r.lico_cost_s, 2)} s a giro non recuperi il tempo della sosta. "
                        f"Converrebbe solo sotto {num(a.break_even_s, 2)} s a giro." + guess)


ALSO = ("In gara il lico serve anche se ti mancano pochi giri per arrivare in fondo, o se sei in scia e non riesci a passare. "
        "Mai mentre ti difendi o attacchi.")


def measure_text(m: Measured | None) -> str:
    if m is None:
        return ("Non ho ancora giri con consumo e tempo misurati per questa combinazione: i numeri qui sopra sono esempi. "
                "Correggili, oppure fai almeno 3 giri validi con il coach acceso.")
    text = f"Tempo e consumi misurati su {m.laps} dei tuoi giri validi: {laptime(m.lap_s)}, {num(m.fuel_l, 2)} l"
    return text + (f" e {num(m.energy * 100, 2)}% di energia" if m.energy > 0 else "") + " a giro."


def stop_text(r: Race, s: Stops | None) -> str:
    """Where the two stop times come from, and what is still missing."""
    how = "Per misurarla: in prova libera entra ai box dalla pista, rifornisci e riparti subito, senza tornare in garage."
    if s is None:
        return f"I tempi di sosta sono esempi. {how}"
    parts = []
    if s.complete:
        n = "1 tua sosta" if s.complete == 1 else f"{s.complete} tue soste"
        parts.append(f"Sosta misurata su {n}: perdi {num(s.lost_s, 0)} s, più il rifornimento.")
    elif s.lost_s > 0:
        n = "1 passaggio" if s.through == 1 else f"{s.through} passaggi"
        parts.append(f"Passare dai box senza fermarti ti è costato {num(s.lost_s, 0)} s, compresi rallentare e ripartire (misurato su {n}). "
                     "Il tempo da fermo, oltre al rifornimento, è ancora da misurare.")
    full = s.refuel_s(r.tank_l, r.fuel_l / r.tank_l, r.energy_pct / 100)
    if full > 0:
        n = "1 rifornimento" if s.fills == 1 else f"{s.fills} rifornimenti"
        parts.append(f"Da vuoto a pieno: {num(full, 0)} s (misurato su {n}).")
    if s.tyre_s > 0:
        parts.append(f"Con il cambio gomme perdi altri {num(s.tyre_s, 0)} s (misurato su {s.tyre_stops}).")
    if not s.complete:
        parts.append(how)
    return " ".join(parts)


def stop_warning(r: Race, least_s: float) -> str:
    if r.stop_s >= least_s:
        return ""
    return (f"«Tempo perso per passare dai box» è {num(r.stop_s, 0)} s: è troppo poco, in corsia si va piano. Così il piano può "
            "avere soste o giri sbagliati. Correggilo in «Modifica i dati della gara».")


def stop_kinds(r: Race) -> str:
    """What is done at the stops, and that the time for the tyres is still to be filled in."""
    every = round(r.tyre_every)
    if every < 1:
        return "Nessun cambio gomme previsto."
    when = "a ogni sosta" if every == 1 else "una sosta sì e una no, dalla seconda" if every == 2 else f"ogni {every} soste"
    return (f"Gomme nuove {when}" + (f": {num(r.tyre_s, 0)} s in più." if r.tyre_s > 0 else
            ". Quanto tempo aggiungono non è ancora scritto né misurato, quindi il piano conta 0 s."))


def lico_measured(m: Measured | None) -> str:
    if m is None or m.lico is None:
        return ("Per misurarlo: nella stessa uscita, dopo il riscaldamento, fai 4 giri normali e poi 4 giri alzando il gas circa 50 m "
                "prima delle staccate più lunghe, senza toccare il freno prima del solito. Li riconosco da solo.")
    c = m.lico
    text = f"Misurato su {c.laps} giri con lico e {c.normal} normali: risparmi il {num(c.save * 100)}% e perdi {num(c.cost_s, 2)} s a giro."
    if c.cost_s <= 0:
        text += " Il tempo perso non si distingue dalla normale variazione tra i giri: rifai la prova con più giri."
    if c.corners:
        text += " Dove costa meno: " + ", ".join(f"{x.name} ({num(x.lost_s, 2)} s per {x.metres:.0f} m)" for x in c.corners[:3]) + "."
    return text


def rain_text(r: Race, a: RainPlan | None) -> str:
    """The rain that is expected in the last part of the race."""
    if a is None and r.rain_from >= 1:
        return f"Il giro {round(r.rain_from)} è oltre la fine della gara: la pioggia non cambia il piano."
    if a is None:
        return "Se prevedi pioggia, scrivi da quale giro in «Modifica i dati della gara»."
    head = f"Pioggia prevista dal giro {round(r.rain_from)}. "
    if a.stop is not None and a.slicks == 0:
        return head + (f"Coincide con la sosta {a.stop} (giro {a.lap}): se la pista è già bagnata monti lì le Wet, senza soste in più. "
                       "Se è ancora asciutta, resta su gomme da asciutto e decidi alla sosta dopo.")
    if a.move is not None:
        return head + f"Puoi spostare la sosta {a.move[0]} al giro {a.move[1]} senza aggiungerne, e montare lì le Wet se è già bagnato."
    where = f"alla sosta {a.stop} (giro {a.lap})" if a.stop is not None else "all'arrivo"
    n = "1 giro" if a.slicks == 1 else f"{a.slicks} giri"
    return head + (f"Fino {where} sono {n} con le gomme da asciutto. Fermarti prima solo per le Wet costa circa {num(a.cost_s, 0)} s: "
                   f"conviene se con le Wet guadagni più di {num(a.even_s)} s a giro.")


def tyres_text(t: Tyres | None) -> str:
    """Medium against wets on the driver's own laps."""
    how = (f"Per confrontarle: con benzina simile fai almeno 3 giri validi con le {t.slick if t else 'Medium'} e 3 con le Wet, dopo il "
           "riscaldamento, con la stessa acqua in pista. Ripeti con più acqua.")
    if t is None or not t.bands:
        return f"Non ho ancora giri sul bagnato. {how}"
    lines = []
    for b in t.bands:
        head = f"Acqua {round(b.low * 100)}-{round(b.high * 100)}%: "
        if b.gain is None:
            lines.append(head + f"{b.slicks} giri con le {t.slick}, {b.wets} con le Wet. Ne servono almeno 3 per tipo.")
        elif abs(b.gain) < 0.5:
            lines.append(head + "si equivalgono.")
        else:
            lines.append(head + f"{'Wet' if b.gain > 0 else t.slick} più veloci di {num(abs(b.gain))} s a giro "
                                f"({b.slicks} giri contro {b.wets}).")
    return "\n".join(lines + ([] if len(t.compared) > 1 else [how]))


def wet_text(dry: Plan, wet: Plan | None, r: Race) -> str:
    if wet is None:
        return ""
    return (f"Se piove per tutta la gara (giri più lenti del {num(r.wet_pct, 0)}%): {wet.laps} giri, {stops(wet.stops)}. "
            f"Ogni stint dura fino a {num(r.stint_laps * r.lap_s * (1 + r.wet_pct / 100) / 60, 0)} minuti.")


SAFETY_CAR = ("Safety car: se sei dentro la finestra della sosta, fermati subito. Prima della finestra resta fuori, "
              "perché aggiungeresti una sosta.")


def window_text(w: tuple[int, int] | None) -> str:
    return "arrivo" if w is None else f"giro {w[0]}" if w[0] >= w[1] else f"giri {w[0]}-{w[1]}"


def rows(r: Race, p: Plan) -> list[tuple[str, ...]]:
    out = []
    for i, s in enumerate(p.stints):
        out.append((str(i + 1), s.driver or "nessuno libero", f"{clock(s.begin, r.start)} - {clock(s.end, r.start)}",
                    f"{s.laps} ({s.first}-{s.first + s.laps - 1})", "pieno" if i == 0 else f"+{s.add * 100:.0f}%{' e gomme' if s.tyres else ''}{', Wet se bagnato' if s.wet else ''}", window_text(s.window)))
    return out


COLUMNS = ("Stint", "Pilota", "Orario", "Giri", "Prima dello stint", "Finestra sosta")


DRIVER_COLUMNS = ("Pilota", "Guida", "Stint", "Benzina", "Energia", "Giro")


def driver_rows(r: Race, p: Plan) -> list[tuple[str, ...]]:
    out = []
    for name, seconds in p.driven().items():
        q = r.of(name)
        out.append((name, clock(seconds), f"fino a {q.stint_laps} giri", f"{num(q.fuel_l, 2)} l",
                    f"{num(q.energy_pct, 2)}%" if q.energy_pct > 0 else "-", laptime(q.lap_s)))
    return out


def stop_order(r: Race) -> str:
    every = round(r.tyre_every)
    if every < 1:
        return "Soste: solo benzina, mai gomme nuove."
    if every == 1:
        return "Soste: benzina e gomme nuove ogni volta."
    if every == 2:
        return "Soste: una di sola benzina, una con anche le gomme, e così via."
    return f"Soste: gomme nuove ogni {every}, le altre solo benzina."


def shared(name: str, r: Race, p: Plan, wet: Plan | None, a: LicoAdvice, measured: bool, rain: str = "") -> str:
    """The whole plan as text, for the team chat."""
    verdict, why = lico_text(r, a, measured)
    lines = [f"PIANO GARA · {name}" if name else "PIANO GARA", f"{num(r.hours)} ore · {headline(r, p)}", limit_text(r), ""]
    for row in rows(r, p):
        lines.append(f"{row[0]}. {row[1]} · {row[2]} · giri {row[3]} · prima: {row[4]} · "
                     + ("arrivo" if row[5] == "arrivo" else f"sosta: {row[5]}"))
    lines += ["", "Tempo di guida: " + ", ".join(f"{n} {clock(t)}" for n, t in p.driven().items()), "", f"{verdict}. {why}",
              rain or wet_text(p, wet, r), SAFETY_CAR]
    return "\n".join(lines)
