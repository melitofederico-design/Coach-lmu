"""What the engineer says (ADR-0022): five short lines per topic, everyday words, numbers from the laps. Pure."""

from __future__ import annotations

from coach_lmu.coaching.setup_advice import _PHASE, finding_text, track_change
from coach_lmu.core.engineer import CONSISTENCY, MISTAKES, Debrief, Outcome, Topic

LINES = ("Cosa succede", "Quanto conta", "Cosa fare", "Cosa sentirai", "Come lo verifichiamo")
RUN = 5                                                  # laps to measure


def sec(x: float) -> str:
    return f"{abs(x):.2f} s".replace(".", ",")


def _n(x: float) -> str:
    return f"{x:.0f}"


def _laps(n: int) -> str:
    return "1 giro" if n == 1 else f"{n} giri"


def _of(rival: bool) -> str:
    return "del pilota più veloce" if rival else "che nel tuo giro migliore"


def _much(t: Topic) -> str:
    many = f"Succede in {t.repeats} giri su {t.of}."
    if t.kind == MISTAKES:
        return f"In {_laps(t.mistakes)} su {len(t.series)} qui c'è un errore grosso: in media {sec(t.loss_s)} a giro."
    if t.kind == "too_fast_in" and t.entry_s < 0:
        until = f" fino a {t.next_name}" if t.next_name else " in uscita"
        return f"In ingresso guadagni {sec(t.entry_s)}, poi perdi {sec(t.exit_s)}{until}. Restano {sec(t.loss_s)} persi a giro. {many}"
    if t.next_name:
        slow = f", dove arrivi più lento di {_n(t.next_dv_kmh)} km/h" if t.next_dv_kmh >= 2 else ""
        return f"Di solito {sec(t.loss_s)} a giro, compresa {t.next_name}{slow}. {many}"
    return f"Di solito {sec(t.loss_s)} a giro. {many}"


def topic_text(t: Topic, rival: bool = False) -> tuple[str, list[str]]:
    """(title, the five lines)."""
    of, a, left = _of(rival), _n(t.step), _n(max(0.0, t.gap - t.step))
    much, run = _much(t), f"{RUN} giri validi. "
    beep = "" if rival or t.gap - t.step < 1 else " Il beep suona più avanti: avvicinati a passi."
    until = f"il tempo fino a {t.next_name} deve calare." if t.next_name else "il tempo in questa curva deve calare."
    as_best = f": portati a {left} m." if t.gap - t.step >= 1 else ": fai come lì."
    if t.kind == CONSISTENCY:
        side = f", di solito {_n(t.gap)} m prima {of}" if t.gap >= 2 else ""
        return f"{t.name}: frena sempre nello stesso punto", [
            f"Freni ogni volta in un punto diverso{side}.", much,
            f"Frena sempre sul beep. Oggi il punto varia di ±{_n(t.current)} m: portalo sotto ±{_n(t.target)} m, senza cercare il tempo.",
            "All'inizio può sembrarti tardi. Se arrivi lungo due volte, torna al tuo punto di prima.",
            f"{run}Guardo solo quanto varia la frenata, non il tempo."]
    if t.kind == MISTAKES:
        return f"{t.name}: prima falla sicura", [
            "Qui sbagli spesso. Finché succede, cercare il tempo non serve.", much,
            f"Frena {a} m prima del solito, finché esce pulita ogni giro.", "Sarai un po' più lento, ma l'auto resta sotto controllo.",
            f"{run}Non deve esserci nessun errore qui."]
    text = {
        "early_brake": ("frena più tardi", f"Freni prima {of} e arrivi alla curva già lento.",
                        f"Frena {a} m più tardi. Oggi freni {_n(t.gap)} m prima {of}{as_best}",
                        f"Entri più veloce. Se vai largo o devi aspettare con il gas, torna indietro di 2 m.{beep}",
                        "La frenata deve spostarsi e " + until),
        "early_lift": ("tieni il gas più a lungo", f"Alzi il piede dal gas prima {of}.",
                       f"Alza il piede {a} m più tardi. Oggi lo fai {_n(t.gap)} m prima {of}{as_best}",
                       "L'auto arriva più veloce: fallo solo se la senti stabile.",
                       "Devi alzare più tardi e " + until),
        "soft_brake": ("frena più forte", f"Premi il freno meno {of}.",
                       f"Arriva al {100 * t.target:.0f}% di pressione. Oggi arrivi al {100 * t.current:.0f}%.",
                       "La frenata si accorcia. Se le ruote si bloccano, torna indietro di metà.",
                       "La pressione deve salire e " + until),
        "over_slow": ("rallenta meno", "Rallenti più del necessario prima del centro della curva.",
                      f"Porta {a} km/h in più a centro curva: da {_n(t.current)} a {_n(t.target)}. Molla il freno in modo più dolce.",
                      "L'auto scorre di più verso l'esterno. Se devi aspettare con il gas, è troppo.",
                      "La velocità minima deve salire e " + until),
        "too_fast_in": ("entra un po' più piano", f"Entri più forte {of}, ma poi acceleri più tardi.",
                        f"Porta {a} km/h in meno a centro curva: da {_n(t.current)} a {_n(t.target)}.",
                        "Ti sembrerà di andare più piano. L'auto sarà pronta prima ad accelerare.",
                        "La velocità minima deve scendere e " + until),
        "late_throttle": ("gas prima", f"Riapri il gas più tardi {of}.",
                          f"Riapri il gas {a} m prima, in modo progressivo. Oggi lo fai {_n(t.gap)} m più tardi {of}.",
                          "L'auto spinge prima verso l'esterno. Se devi togliere gas in uscita, hai anticipato troppo.",
                          "Il gas deve arrivare prima e " + until),
        "slow_throttle": ("arriva prima a gas pieno", f"Riapri il gas in tempo, ma ci metti di più {of} ad aprirlo tutto.",
                          f"Arriva a gas pieno {a} m prima. Oggi ci arrivi {_n(t.gap)} m più tardi {of}. Apri lo sterzo mentre acceleri.",
                          "Le ruote dietro lavorano di più. Se il posteriore si muove, torna indietro.",
                          "Il gas pieno deve arrivare prima e " + until),
    }[t.kind]
    return f"{t.name}: {text[0]}", [text[1], much, text[2], text[3], run + text[4]]


def change_text(f, ch) -> list[str]:
    """The five lines of a setup change."""
    more = "sottosterzo (l'auto gira meno di quanto chiedi)" if f.behaviour == "under" else "il posteriore che scappa"
    return [f"{_PHASE[f.phase].capitalize()} è peggiorato {more}, in quasi tutte le curve di quel tipo.",
            finding_text(f) + " Quanto tempo costa non lo so ancora.",
            f"{ch.text}. Cambia solo questo e salva l'assetto nel gioco.",
            f"{ch.why} {ch.caution}".strip(),
            f"{RUN} giri validi in una nuova sessione. Il problema deve calare e il giro tipico non deve peggiorare."]


def reliability_text(t: Topic) -> str:
    why = {"many": f"{t.of} giri contati, quasi tutti nello stesso verso",
           "few": f"solo {t.of} giri contati",
           "mistakes": f"{_laps(t.mistakes)} con un errore " + ("non è contato" if t.mistakes == 1 else "non sono contati"),
           "repeats": f"in {_laps(t.of - t.repeats)} su {t.of} non succede",
           "tow": "senza la benzina di tutti i giri non posso escludere scia o auto più leggera"}[t.why]
    return f"Affidabilità {'alta' if t.reliability == 'high' else 'media'}: {why}."


def data_text(t: Topic) -> str:
    out = "Misurati: tempi, freno, gas e velocità."
    if t.next_name or t.kind == "too_fast_in":
        out += " Stimato: quanto della perdita dopo nasce qui."
    return out + " Regola generale: l'effetto che sentirai."


def verdict_text(d: Debrief) -> str:
    if not d.enough:
        return (f"Non ho abbastanza giri per darti un consiglio. Con pista simile hai {_laps(d.laps)} "
                f"{'valido' if d.laps == 1 else 'validi'}: ne servono almeno {RUN}. "
                f"Fanne {'ancora uno' if RUN - d.laps == 1 else f'altri {RUN - d.laps}'}, oltre a uscita e riscaldamento. "
                "Finché non scegli una prova, in pista la radio tace.")
    if not d.topics:
        if d.unclear:
            return "Perdi ancora qualcosa, ma i dati non mi dicono perché. Non ti faccio cambiare niente."
        return "Sei vicino al tuo meglio in tutte le curve. Continua così, senza cambiare niente."
    t = d.topics[0]
    if t.kind == MISTAKES:
        return f"Prima gli errori, poi il tempo. {t.name} ti costa più di tutto il resto."
    if t.kind == CONSISTENCY:
        return "Il tempo è nella frenata, che cambia da un giro all'altro. Prima la costanza, poi la velocità."
    out = "Il ritmo c'è. " if d.typical - d.best <= 0.01 * d.best else "Dal tuo giro migliore a quello tipico c'è ancora distanza. "
    return out + f"Il tempo da cercare adesso è in {t.name}" + (f", perché lo paghi anche in {t.next_name}." if t.next_name else ".")


def unclear_text(d: Debrief) -> str:
    link = {"trade": lambda u: f"è il prezzo di {u.before_name}, dove guadagni {sec(u.gain_s)}. In tutto cambia poco",
            "chain": lambda u: f"ci arrivi già più lento da {u.before_name}: correggi quella e migliora anche questa"}
    why = {"straight": "lo perdi a gas pieno: può essere scia o benzina, non la guida",
           "before": "ci arrivi già più lento, ma nella curva prima non vedo un errore: può essere scia o benzina",
           "unknown": "non c'è una causa chiara: guarda la traiettoria in «Analisi»"}
    return "\n".join(f"{u.name}, {sec(u.loss_s)} a giro: "
                     + (link[u.reason](u) if u.reason in link else why[u.reason])
                     + "." for u in d.unclear[:3])


def bad_laps_text(d: Debrief) -> str:
    if not d.bad_laps:
        return "Nessun errore grosso."
    parts = [f"giro {b.label} ({b.lost_s:.1f} s persi in {', '.join(b.corners[:3])}{' e altre' if len(b.corners) > 3 else ''})".replace(".", ",", 1)
             for b in sorted(d.bad_laps, key=lambda b: -b.lost_s)[:3]]
    more = len(d.bad_laps) - len(parts)
    return ("In quelle curve non li ho contati: " + "; ".join(parts)
            + (f"; e un altro giro con un errore più piccolo" if more == 1 else f"; e altri {more} giri con errori più piccoli" if more else "") + ".")


def _num(row: dict, x: float | None) -> str:
    if x is None:
        return "–"
    if row["kind"] == MISTAKES:
        return f"{100 * x:.0f}% dei giri con un errore"
    unit = {"brake_spread": "±{:.0f} m", "vmin_kmh": "{:.0f} km/h", "brake_peak": "{:.0f}%"}
    if row["metric"] == "brake_peak":
        x *= 100
    return unit.get(row["metric"], "{:.0f} m").format(x)


def outcome_text(row: dict, o: Outcome, cfg: dict) -> str:
    """What the laps say about the trial."""
    setup = row["kind"] == "setup"
    if o.kind == "waiting":
        return f"Finora {_laps(o.laps)} {'valido' if o.laps == 1 else 'validi'} dopo l'inizio della prova: ne servono almeno {RUN}."
    if o.kind == "track":
        return f"La pista è cambiata{track_change(o.was, o.now, cfg)}: il confronto non vale. Ripeti con condizioni simili."
    if o.kind == "fuel":
        return "La benzina era troppo diversa: il confronto non vale. Ripeti con lo stesso carico."
    if o.kind == "no_setup":
        return "Non so quale assetto hai usato: indicalo nella pagina «Assetto»."
    if o.kind == "mixed":
        return "Hai cambiato più di una regolazione: non posso dire quale ha funzionato. Lascia solo quella della prova."
    if o.kind == "not_done":
        if setup:
            return "Nell'assetto salvato non vedo la modifica. Falla nel gioco, salva l'assetto e rifai la prova."
        return "Nei giri nuovi non vedo ancora il cambiamento" + (f" ({_moved(row, o)})" if o.after is not None else "") + ". Riprova."
    if o.kind == "partly":
        return f"Stai migliorando ({_moved(row, o)}), ma non basta ancora. Continua così."
    if setup:
        t = "" if o.change_s is None else (f"Giro tipico quasi uguale ({sec(o.change_s)} di differenza)." if o.kind != "refuted" and abs(o.change_s) < (o.noise_s or 0)
             else f"Giro tipico {sec(o.change_s)} più {'veloce' if o.change_s < 0 else 'lento'}.")
        if o.before is not None:
            t += f" Sterzo in più {_PHASE[row['phase']]}: da {100 * o.before:.0f}% a {100 * o.after:.0f}%."
        out = t.strip() or "Troppi pochi dati per dirlo."
    elif o.change_s is None:
        out = _moved(row, o).capitalize() + "."
    elif o.kind == "unclear":
        out = f"Fatto ({_moved(row, o)}), ma sul tempo non si vede una differenza."
    else:
        out = f"{_moved(row, o).capitalize()}. Tempo in quel tratto: {sec(o.change_s)} in {'meno' if o.change_s < 0 else 'più'}."
    return out + (" Il grip non era registrato in tutti i giri: può aver influito la pista." if o.unsure else "")


def _moved(row: dict, o: Outcome) -> str:
    if row["metric"] in ("brake_point", "throttle_on", "full_throttle", "lift_point") and row["kind"] != MISTAKES and None not in (o.before, o.after):
        d = o.after - o.before
        what = {"brake_point": "frenata", "throttle_on": "gas", "full_throttle": "gas pieno", "lift_point": "piede alzato"}[row["metric"]]
        return f"{what}: {abs(d):.0f} m {'dopo' if d > 0 else 'prima'}"
    return f"da {_num(row, o.before)} a {_num(row, o.after)}"


def decision_text(row: dict, o: Outcome) -> str:
    return {"confirmed": "Confermato: tienilo.", "refuted": "Mi ero sbagliato: torna a come facevi prima.",
            "unclear": "Non si può dire: tieni quello che ti piace di più."}[o.kind]


def plan(d: Debrief, action: str, prediction: str, setup_ref: str, setup_trial: bool = False, warm: int = 4) -> list[tuple[str, str]]:
    """The next run, line by line."""
    fuel = (f"Parti con circa il {100 * d.fuel:.0f}% del serbatoio, come l'ultima volta." if d.fuel is not None
            else "La stessa quantità dell'ultima volta.") + " Se cambia troppo, il confronto non vale."
    name = setup_ref.split("/")[-1]
    return [("Obiettivo", action or "Raccogliere giri puliti, senza cambiare niente."),
            ("Giri", f"1 di uscita, {warm} per scaldare le gomme (non contano), {RUN} da misurare, 1 di rientro."),
            ("Benzina", fuel),
            ("Assetto", "Solo la modifica della prova." if setup_trial else f"«{name}», senza modifiche." if name else "Lo stesso dell'ultima volta, senza modifiche."),
            ("Non toccare", "Tutto il resto. Se cambi due cose insieme, non sappiamo quale ha funzionato."),
            ("Fermati se", "Inizia a piovere, o sbagli due giri di fila nel punto della prova."),
            ("Funziona se", prediction or f"Hai almeno {RUN} giri validi con pista simile.")]


# --------------------------------------------------------------------------- radio: fewer than 12 words

RADIO_TRACK = "Pista cambiata. Sospendo la prova."
RADIO_LOST = "Giro da scartare. Respira, si riparte."
_NUMBERS = ("Zero", "Un", "Due", "Tre", "Quattro", "Cinque", "Sei", "Sette", "Otto", "Nove", "Dieci")
_RADIO = {"early_brake": "frena un po' più tardi", "early_lift": "alza il piede più tardi", "soft_brake": "frena più forte",
          "over_slow": "rallenta un po' meno", "too_fast_in": "entra un po' più piano", "late_throttle": "gas un po' prima",
          "slow_throttle": "gas pieno un po' prima", CONSISTENCY: "frena sul beep", MISTAKES: "frena un po' prima"}


def _spoken(n: int) -> str:
    return _NUMBERS[n] if 0 <= n < len(_NUMBERS) else str(n)


def _short(name: str) -> str:
    """A name chosen by the driver can be long: the radio has twelve words in all."""
    return " ".join(name.split()[:4])


def radio_reminder(trial: dict, name: str) -> str:
    return f"{_short(name)}, {_RADIO[trial['kind']]}."


def radio_good(name: str) -> str:
    return f"Bene {_short(name)}. Ancora così."


def radio_back(trial: dict) -> str:
    return {"brake_point": "Troppo tardi. Torna alla frenata di prima.", "throttle_on": "Troppo presto. Torna al punto di prima.",
            }.get(trial["metric"], "È troppo. Torna a come facevi prima.")


def radio_progress(done: int, left: int) -> str:
    return ("Un giro buono. " if done == 1 else f"{_spoken(done)} giri buoni. ") + ("Ne serve un altro." if left == 1 else f"Ne servono altri {_spoken(left).lower()}.")


def radio_end(done: int) -> str:
    return f"{_spoken(done)} giri buoni. Prova finita, puoi rientrare."
