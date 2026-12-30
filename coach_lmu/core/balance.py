"""Understeer and slides measured from the driver's laps (ADR-0019). Pure.

At moderate cornering a car needs a steering of ``a * r / v + b * r * v`` (yaw rate r, speed v): a and b are
fitted on the driver's own laps. Beyond that range, steering above the need is the front sliding wide and
steering well below it is the driver catching the rear. Every car shows some extra steering at the limit, so
the numbers serve to compare corners, phases and setups of one car, not to judge a car in the absolute.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from coach_lmu.core.corners import CornerDef
from coach_lmu.core.laps import LapTrace

PHASES = ("entry", "mid", "exit")


@dataclass(frozen=True)
class SteerModel:
    a: float
    b: float
    r2: float

    def need(self, lap: LapTrace) -> np.ndarray:
        v = np.maximum(lap.speed, 5.0)
        return self.a * lap.yaw_rate / v + self.b * lap.yaw_rate * v


def fit(laps: list[LapTrace], cfg: dict) -> SteerModel | None:
    """None when the laps do not follow the formula well enough (rain, few laps): then nothing is measured."""
    if not laps:
        return None
    v, r, s, br = (np.concatenate([getattr(t, n) for t in laps]) for n in ("speed", "yaw_rate", "steering", "brake"))
    lat = np.abs(v * r)
    m = (v > cfg["fit_min_speed"]) & (lat > cfg["fit_lateral"][0]) & (lat < cfg["fit_lateral"][1]) & (br < 0.02)
    if m.sum() < cfg["fit_min_points"]:
        return None
    x = np.c_[r[m] / v[m], r[m] * v[m]]
    (a, b), *_ = np.linalg.lstsq(x, s[m], rcond=None)
    var = float(s[m].var())
    r2 = 1 - float((s[m] - x @ (a, b)).var()) / var if var > 0 else 0.0
    return SteerModel(float(a), float(b), r2) if r2 >= cfg["fit_min_r2"] else None


@dataclass
class PhaseBalance:
    extra: list[float] = field(default_factory=list)     # per lap: steering beyond the need, as a share of it
    slides: list[bool] = field(default_factory=list)     # per lap: the rear had to be caught


@dataclass
class CornerBalance:
    number: int
    name: str
    vmin_kmh: float
    phases: dict[str, PhaseBalance]


def _runs(mask: np.ndarray, t: np.ndarray, shortest: float) -> list[tuple[int, int]]:
    edges = np.flatnonzero(np.diff(np.r_[0, mask.astype(int), 0]))
    return [(i, j) for i, j in zip(edges[::2], edges[1::2]) if t[j - 1] - t[i] >= shortest]


def measure(laps: list[LapTrace], corners: list[CornerDef], model: SteerModel, cfg: dict) -> list[CornerBalance]:
    out = []
    for c in corners:
        phases = {p: PhaseBalance() for p in PHASES}
        vmin = []
        for lap in laps:
            i = np.flatnonzero((lap.d >= c.start_d) & (lap.d <= c.end_d))
            if len(i) < 5:
                continue
            need = model.need(lap)[i]
            side = np.sign(need.sum())
            need, steer = need * side, lap.steering[i] * side
            v, t = lap.speed[i], lap.t[i]
            lat = np.abs(v * lap.yaw_rate[i])
            # an esse turns the other way for a while: that part is not this corner, and not a slide
            on = (lat > cfg["cornering_share"] * np.percentile(lat, 95)) & (need > 0)
            apex = int(np.argmin(v))
            vmin.append(float(v[apex]) * 3.6)
            braking, gas = lap.brake[i] > 0.05, lap.throttle[i] >= 0.3
            after = np.arange(len(i)) >= apex
            where = {"entry": on & braking & ~after, "mid": on & ~braking & ~gas, "exit": on & gas & after}
            caught = np.zeros(len(i), bool)
            for a, b in _runs(on & (steer < cfg["slide_share"] * need), t, cfg["slide_min_s"]):
                caught[a:b] = True
            for p, m in where.items():
                if m.sum() < 5 or need[m].mean() < cfg["min_need"]:
                    continue
                phases[p].extra.append(float((steer[m] - need[m]).mean() / need[m].mean()))
                phases[p].slides.append(bool(caught[m].any()))
        if vmin:
            out.append(CornerBalance(c.number, c.name, float(np.median(vmin)), phases))
    return out


@dataclass(frozen=True)
class Finding:
    """One problem: in how many of the corners where it could show it shows, lap after lap."""

    behaviour: str                # "under" | "over"
    phase: str                    # "entry" | "mid" | "exit" | "fast"
    corners: tuple[str, ...]      # where it shows, worst first
    of: int                       # corners of this kind with enough laps
    amount: float                 # under: median extra steering there; over: share of laps with a slide
    general: bool                 # in most corners. Otherwise those corners: the line, the kerb, the driver
    now: float | None = None      # the amount against the session of the best lap, both with one formula ...
    before: float | None = None   # ... and on the corners both have
    worse: bool = False



def levels(balance: list[CornerBalance], cfg: dict) -> dict[str, dict[str, float]]:
    """Extra steering per phase and corner, to compare two setups on the same corners."""
    out: dict[str, dict[str, float]] = {}
    for c in balance:
        fast = c.vmin_kmh >= cfg["fast_corner_kmh"]
        for p, b in c.phases.items():
            if len(b.extra) >= cfg["min_laps"]:
                name = "fast" if fast else p
                worst = out.setdefault(name, {})
                worst[c.name] = max(worst.get(c.name, -1.0), float(np.median(b.extra)))
    return out


def findings(balance: list[CornerBalance], cfg: dict) -> list[Finding]:
    out = []
    for phase in (*PHASES, "fast"):
        rows = []
        for c in balance:
            fast = c.vmin_kmh >= cfg["fast_corner_kmh"]
            if fast != (phase == "fast"):
                continue
            parts = [c.phases[p] for p in (PHASES if phase == "fast" else (phase,)) if len(c.phases[p].extra) >= cfg["min_laps"]]
            if parts:
                rows.append((c.name, max(parts, key=lambda p: float(np.median(p.extra))), max(parts, key=lambda p: np.mean(p.slides))))
        under = sorted(((float(np.median(u.extra)), n) for n, u, _ in rows
                        if np.mean([x > cfg["under_extra"] for x in u.extra]) >= cfg["repeat_share"]), reverse=True)
        over = sorted(((float(np.mean(o.slides)), n) for n, _, o in rows if np.mean(o.slides) >= cfg["repeat_share"]), reverse=True)
        for kind, hits in (("under", under), ("over", over)):
            if hits:
                out.append(Finding(kind, phase, tuple(n for _, n in hits), len(rows), float(np.median([x for x, _ in hits])),
                                   len(hits) >= max(cfg["general_min_corners"], cfg["general_share"] * len(rows))))
    # general problems first, then the ones seen in more corners
    return sorted(out, key=lambda f: (not f.general, -len(f.corners) / f.of, -f.amount))


def _amounts(balance: list[CornerBalance], f: Finding, cfg: dict) -> dict[str, float]:
    out = {}
    for c in balance:
        parts = [c.phases[p] for p in (PHASES if f.phase == "fast" else (f.phase,)) if len(c.phases[p].extra) >= cfg["min_laps"]]
        if c.name in f.corners and parts:
            out[c.name] = max(float(np.median(p.extra)) if f.behaviour == "under" else float(np.mean(p.slides)) for p in parts)
    return out


def compare(found: list[Finding], laps: list[LapTrace], best: list[LapTrace], corners: list[CornerDef],
            cfg: dict) -> list[Finding]:
    """The findings next to the session of the best lap. The extra steering alone proves little: every car has some."""
    if min(len(laps), len(best)) < cfg["min_laps"] or (model := fit([*laps, *best], cfg)) is None:
        return found
    now, before = (measure(x, corners, model, cfg) for x in (laps, best))
    out = []
    for f in found:
        a, b = _amounts(now, f, cfg), _amounts(before, f, cfg)
        both = a.keys() & b.keys()
        if both and len(both) >= len(f.corners) / 2:
            x, y = (float(np.mean([d[c] for c in sorted(both)])) for d in (a, b))
            f = replace(f, now=x, before=y, worse=x - y >= cfg["small_effect" if f.behaviour == "under" else "slide_worse"])
        out.append(f)
    return sorted(out, key=lambda f: not f.worse)
