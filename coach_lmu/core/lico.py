"""Lift and coast: which laps had it, what it saved and what it cost, corner by corner. Pure (ADR-0026)."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from coach_lmu.core.corners import CornerDef
from coach_lmu.core.laps import LapTrace, SessionNumbers
from coach_lmu.sources.base import CAR_FIELDS, CarState, SessionInfo, TelemetrySample

_FUEL, _ENERGY = CAR_FIELDS.index("fuel"), CAR_FIELDS.index("virtual_energy")


@dataclass(frozen=True)
class LapUse:
    fuel_l: float
    energy: float                      # share 0..1; 0: the car does not use it


@dataclass(frozen=True)
class CornerCost:
    number: int
    name: str
    metres: float                      # more coasting than usual before the brakes
    lost_s: float

    @property
    def per_10m(self) -> float:
        return self.lost_s / self.metres * 10


@dataclass(frozen=True)
class Lico:
    save: float                        # share of what limits the stint, per lap
    cost_s: float                      # per lap
    laps: int
    normal: int
    corners: list[CornerCost] = field(default_factory=list)     # cheapest first


@dataclass(frozen=True)
class Measured:
    lap_s: float
    fuel_l: float
    energy: float
    full_l: float                      # the most fuel seen on board
    laps: int
    lico: Lico | None = None


def use_by_lap(events) -> tuple[dict[tuple[int, int], LapUse], float]:
    """What every lap burnt, by (game session, lap number) as in ``split_laps``; and the most fuel on board."""
    out: dict[tuple[int, int], LapUse] = {}
    number = SessionNumbers()
    session, lap, start, now, most, refill = 0, None, None, None, 0.0, False
    for e in events:
        if isinstance(e, SessionInfo):
            session, lap, start, now = number.start(e.session), None, None, None
        elif isinstance(e, CarState):
            new = float(e.car[_FUEL]), float(e.car[_ENERGY])
            refill = refill or (now is not None and (new[0] > now[0] + 0.05 or new[1] > now[1] + 0.0005))
            now, most = new, max(most, new[0])
            start = start or now
        elif isinstance(e, TelemetrySample) and e.lap_number != lap:
            if lap is not None and start and now and not refill:
                out[(session, lap)] = LapUse(start[0] - now[0], max(0.0, start[1] - now[1]))
            if lap is not None and e.lap_number < lap:
                session = number.restart()
            number.driven()
            lap, start, refill = e.lap_number, now, False
    return out, most


def coasting(lap: LapTrace, corners: list[CornerDef], cfg: dict) -> np.ndarray:
    """Metres off both pedals between the last push on the throttle and the brakes, per corner."""
    out, begin = [], 0.0
    for c in corners:
        i = np.flatnonzero((lap.d >= begin) & (lap.d <= c.apex_d))
        begin = c.apex_d                                     # the lift starts well before the corner's own segment
        push = np.flatnonzero(lap.throttle[i] > cfg["throttle_on"])
        if not len(push):
            out.append(0.0)
            continue
        i = i[push[0]:]
        braking = np.flatnonzero(lap.brake[i] > cfg["brake_off"])
        i = i[:braking[0]] if len(braking) else i
        out.append(float(np.sum(lap.throttle[i] < cfg["throttle_off"])) * lap.step)
    return np.array(out)


def split(laps: list[LapTrace], corners: list[CornerDef], cfg: dict) -> tuple[list[LapTrace], list[LapTrace], np.ndarray]:
    """(laps driven normally, laps with lift and coast, usual coasting per corner)."""
    if not laps or not corners:
        return list(laps), [], np.zeros(len(corners))
    m = np.array([coasting(t, corners, cfg) for t in laps])
    usual = np.percentile(m, 25, axis=0)
    more = m - usual
    lico = (np.sum(more >= cfg["corner_extra_m"], axis=1) >= cfg["min_corners"]) & (more.sum(axis=1) >= cfg["lap_extra_m"])
    return [t for t, x in zip(laps, lico) if not x], [t for t, x in zip(laps, lico) if x], usual


def measure(sessions: list[tuple[list[LapTrace], dict, float]], corners: list[CornerDef], cfg: dict) -> Measured | None:
    """``sessions``: (valid laps, use_by_lap(...) of the recording), oldest first. The last ones count."""
    key = lambda t: (t.meta["game_session"], t.meta["lap_number"])
    every = [t for laps, _, _ in sessions for t in laps]
    _, with_it, usual = split(every, corners, cfg)
    is_lico = {id(t) for t in with_it}
    rows = [(i, t, uses[key(t)]) for i, (laps, uses, _) in enumerate(sessions) for t in laps if key(t) in uses]
    normal = [r for r in rows if id(r[1]) not in is_lico][-cfg["last_laps"]:]
    if len(normal) < cfg["min_laps"]:
        return None
    med = lambda values: float(np.median(list(values)))
    lico = None
    for i in reversed(range(len(sessions))):                 # same outing: same tyres, same track
        a = [r for r in rows if r[0] == i and id(r[1]) not in is_lico]
        b = [r for r in rows if r[0] == i and id(r[1]) in is_lico]
        if min(len(a), len(b)) < cfg["min_laps"]:
            continue
        energy = med(r[2].energy for r in a) > 0
        what = (lambda u: u.energy) if energy else (lambda u: u.fuel_l)
        save = 1 - med(what(r[2]) for r in b) / med(what(r[2]) for r in a)
        costs = []
        for k, c in enumerate(corners):
            extra = med(coasting(r[1], corners, cfg)[k] for r in b) - usual[k]
            if extra < cfg["corner_extra_m"]:
                continue
            begin = corners[k - 1].apex_d if k else 0.0      # apex to apex: the time lost while lifting counts too
            time = lambda r: r[1].time_at(c.apex_d) - r[1].time_at(begin)
            costs.append(CornerCost(c.number, c.name, extra, med(map(time, b)) - med(map(time, a))))
        lico = Lico(save, med(r[1].lap_time for r in b) - med(r[1].lap_time for r in a), len(b), len(a),
                    sorted(costs, key=lambda c: c.per_10m))
        break
    return Measured(med(r[1].lap_time for r in normal), med(r[2].fuel_l for r in normal), med(r[2].energy for r in normal),
                    max(m for _, _, m in sessions), len(normal), lico)
