"""What the team card says while somebody else drives (ADR-0033)."""

from __future__ import annotations

from coach_lmu.coaching import pitwall_it as W
from coach_lmu.coaching.strategy_it import num
from coach_lmu.core.strategy import Plan, Race, parse_drivers
from coach_lmu.core.team import TeamCall

NO_CAR = "Non trovo la vostra auto nella sessione: sceglila qui sotto."
NO_LOAD = "Non so quanto c'è a bordo. Leggilo in LMU e scrivilo qui sotto, oppure aspetta la prossima sosta."


def state(t: TeamCall, r: Race) -> str:
    who = f"Al volante: {t.driver}. " if t.driver else ""
    if t.left is None:
        return who + NO_LOAD
    what = "energia" if r.energy_pct > 0 and r.of(t.driver).energy_limits else "benzina"
    how = "letta da LMU" if t.read else "stima: se in LMU è diversa, correggila qui sotto"
    return f"{who}A bordo: {what} al {round(t.left * 100)}% ({how}). Soste fatte: {t.stops}."


def call(t: TeamCall) -> str:
    return W.panel(t.call)


def each_text(r: Race, p: Plan | None) -> str:
    """Whose stint is short, and what would make it as long as the longest."""
    if p is None or not r.each:
        return ""
    names = [d.name for d in parse_drivers(r.drivers)]
    laps = {n: r.of(n).stint_laps for n in names}
    best = max(laps.values(), default=0)
    out = []
    for n in names:
        line = f"{n}: {laps[n]} giri a stint"
        q = r.of(n)
        if laps[n] < best:
            goal = 1 / (best + r.reserve_laps)
            limit = f"{num(goal * 100, 2)}% di energia" if q.energy_pct > 0 and q.energy_limits else f"{num(goal * q.tank_l, 2)} l"
            line += f", per farne {best} deve stare sotto {limit} a giro"
        out.append(line + ".")
    return "\n".join(out)
