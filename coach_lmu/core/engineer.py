"""The race engineer's reasoning on one session (ADR-0022). Pure, no texts.

Order: are the laps good enough, where is most time lost, why, one change. Every number is typical (median) and
comes from the laps without a big mistake. A loss that shows in the next corner is charged to the exit it comes from.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from coach_lmu.core import causes, track
from coach_lmu.core.causes import CauseKind as C
from coach_lmu.core.corners import CornerDef
from coach_lmu.core.laps import LapTrace
from coach_lmu.core.metrics import CornerMetrics, lap_metrics
from coach_lmu.core.setup import Verdict, verdict

CONSISTENCY, MISTAKES, LIFT = "consistency", "mistakes", "early_lift"


@dataclass(frozen=True)
class Topic:
    """One thing to work on in one corner."""

    kind: str                          # CONSISTENCY, MISTAKES or a CauseKind value
    corner: int
    name: str
    loss_s: float                      # typical seconds per lap, here and in the next corner
    here_s: float
    next_s: float                      # the part paid in the next corner, 0 when it does not show there
    next_name: str
    next_dv_kmh: float                 # slower by this when reaching it
    repeats: int                       # laps that lose time, out of ``of``
    of: int
    mistakes: int                      # laps left out
    series: tuple[tuple[float, bool], ...]   # per lap: seconds lost, counted
    metric: str                        # what to change ...
    direction: int                     # ... upwards or downwards ...
    step: float                        # ... by how much this time
    current: float
    target: float
    gap: float                         # distance from the reference, for the text
    reliability: str                   # "high" | "medium"
    why: str                           # "many" | "few" | "mistakes" | "repeats" | "tow"
    entry_s: float = 0.0
    exit_s: float = 0.0

    @property
    def id(self) -> tuple[int, str]:
        return self.corner, self.kind


@dataclass(frozen=True)
class Unclear:
    """Time lost that is not the driver's to correct, or that the laps do not explain."""

    name: str
    loss_s: float
    reason: str                        # "straight" | "before" | "chain" | "trade" | "unknown"
    gain_s: float = 0.0                # for "trade": gained in the corner before, and paid here
    before_name: str = ""              # the corner before; for the first one, the last of the lap


@dataclass(frozen=True)
class BadLap:
    label: int                         # lap number in the game
    lost_s: float
    corners: tuple[str, ...]


@dataclass
class Debrief:
    laps: int                          # valid laps driven on a similar track
    enough: bool
    best: float
    typical: float
    track: dict
    fuel: float | None                 # share of the tank at the first valid lap
    topics: list[Topic] = field(default_factory=list)
    unclear: list[Unclear] = field(default_factory=list)
    bad_laps: list[BadLap] = field(default_factory=list)


def _lift_point(lap: LapTrace, c: CornerDef, full: float) -> float | None:
    """Where the driver last had full throttle before the apex."""
    i = np.flatnonzero((lap.d <= c.apex_d) & (lap.d >= c.seg_start - 200) & (lap.throttle >= full))
    return float(lap.d[i[-1]]) if len(i) else None


def value(metric: str, lap: LapTrace, m: CornerMetrics, c: CornerDef, cfg: dict) -> float | None:
    if metric == "lift_point":
        return _lift_point(lap, c, cfg["engineer"]["lift_throttle"])
    return getattr(m, metric)


def typical_value(metric: str, laps: list[LapTrace], ms: list[CornerMetrics], c: CornerDef, cfg: dict) -> float | None:
    v = [x for t, m in zip(laps, ms) if (x := value(metric, t, m, c, cfg)) is not None]
    return float(np.median(v)) if v else None


def spread(ms: list[CornerMetrics]) -> float | None:
    v = [m.brake_point for m in ms if m.brake_point is not None]
    return float(np.std(v, ddof=1)) if len(v) >= 3 else None


def mistakes(total: np.ndarray, cfg: dict) -> np.ndarray:
    return total > np.median(total) + cfg["causes"]["mistake_s"]


def _reliability(of: int, repeats: int, wrong: int, exit_side: bool, fuel_known: bool, cfg: dict) -> tuple[str, str]:
    e = cfg["engineer"]
    if of < e["high_laps"]:
        return "medium", "few"
    if wrong > 0.1 * (of + wrong):
        return "medium", "mistakes"
    if repeats < e["high_repeat"] * of:
        return "medium", "repeats"
    if exit_side and not fuel_known:
        return "medium", "tow"
    return "high", "many"


def _plan(kind: C, laps, ms, ref, rm, c, cfg) -> tuple[str, int, float, float, float] | None:
    """(metric, direction, step, current, distance from the reference)."""
    e, k = cfg["engineer"], cfg["coaching"]
    metric, direction, most, least = {
        C.EARLY_BRAKE: ("brake_point", +1, e["max_brake_step_m"], e["min_brake_step_m"]),
        C.EARLY_LIFT: ("lift_point", +1, e["max_brake_step_m"], e["min_brake_step_m"]),
        C.SOFT_BRAKE: ("brake_peak", +1, e["max_pressure_step"], k["pressure_min_diff"]),
        C.OVER_SLOW: ("vmin_kmh", +1, k["max_vmin_step_kmh"], k["vmin_min_diff_kmh"]),
        C.TOO_FAST_IN: ("vmin_kmh", -1, e["max_slower_step_kmh"], k["vmin_min_diff_kmh"]),
        C.LATE_THROTTLE: ("throttle_on", -1, e["max_throttle_step_m"], k["throttle_min_diff_m"]),
        C.SLOW_THROTTLE: ("full_throttle", -1, e["max_throttle_step_m"], k["throttle_min_diff_m"]),
    }[kind]
    now, best = typical_value(metric, laps, ms, c, cfg), value(metric, ref, rm, c, cfg)
    if now is None or best is None:
        return None
    gap = (best - now) * direction
    return (metric, direction, min(gap, most), now, gap) if gap >= least else None


def topics(laps: list[LapTrace], ref: LapTrace, corners: list[CornerDef], cfg: dict,
           refuted: set[tuple[int, str]] = frozenset()) -> tuple[list[Topic], list[Unclear], list[BadLap]]:
    """``laps``: valid laps of the session on a similar track, the reference left out."""
    e, k = cfg["engineer"], cfg["coaching"]
    thr = {**k, **cfg["causes"]}
    mets = [lap_metrics(t, corners, cfg["metrics"], cfg["corners"]["smoothing_m"]) for t in laps]
    ref_m = lap_metrics(ref, corners, cfg["metrics"], cfg["corners"]["smoothing_m"])
    n = len(laps)
    parts, wrong = [], []
    for i, c in enumerate(corners):
        rows = [causes.split(t, m[i], ref, ref_m[i], c, thr["throttle_min_diff"]) for t, m in zip(laps, mets)]
        if any(r is None for r in rows):
            rows = None
        parts.append(rows)
        total = np.array([sum(r.values()) for r in rows]) if rows else np.zeros(n)
        wrong.append(mistakes(total, cfg))
    lost = {o: [np.array([r[o] for r in rows]) if rows else np.zeros(n) for rows in parts] for o in causes.ORIGINS}
    total = [sum(lost[o][i] for o in causes.ORIGINS) for i in range(len(corners))]
    fuel_known = ref.meta.get("fuel") is not None and all(t.meta.get("fuel") is not None for t in laps)

    found, unclear = [], []
    for i, c in enumerate(corners):
        if parts[i] is None:
            continue
        rm, ms_all = ref_m[i], [m[i] for m in mets]
        ok = ~wrong[i]
        nxt, next_name, dv = np.zeros(n), "", 0.0
        if i + 1 < len(corners) and parts[i + 1] is not None:
            both = ok & ~wrong[i + 1]
            inherited = lost["previous"][i + 1]
            if both.sum() >= e["min_clean_laps"] and np.median(inherited[both]) >= k["min_loss_s"] \
                    and np.mean(inherited[both] > 0) >= cfg["causes"]["repeat_share"]:
                nxt, ok, next_name = inherited, both, corners[i + 1].name
                j = int(np.searchsorted(ref.d, corners[i + 1].seg_start))
                dv = float(np.median([(ref.speed[j] - t.speed[j]) * 3.6 for t, g in zip(laps, ok) if g]))
        if ok.sum() < e["min_clean_laps"]:
            continue
        own = total[i] - lost["previous"][i]             # what is lost before this corner is not of this corner
        whole = own + nxt
        loss, of, n_wrong = float(np.median(whole[ok])), int(ok.sum()), int(wrong[i].sum())
        repeats = int((whole[ok] > 0).sum())
        entry, leaving = float(np.median(lost["entry"][i][ok])), float(np.median((lost["exit"][i] + nxt)[ok]))
        series = tuple((float(x), bool(g)) for x, g in zip(whole, ok))
        ts, ms = [t for t, g in zip(laps, ok) if g], [m for m, g in zip(ms_all, ok) if g]

        def add(kind: str, seconds: float, metric: str, direction: int, step: float, now: float, target: float, gap: float,
                exit_side: bool = False) -> None:
            if (c.number, kind) not in refuted:
                found.append(Topic(kind, c.number, c.name, seconds, float(np.median(own[ok])), float(np.median(nxt[ok])), next_name, dv,
                                   repeats, of, n_wrong, series, metric, direction, step, now, target, gap,
                                   *_reliability(of, repeats, n_wrong, exit_side, fuel_known, cfg), entry, leaving))

        sigma = spread(ms_all[-cfg["metrics"]["consistency_last_n_laps"]:])
        limit = k["inconsistent_brake_std_m"]
        many = n_wrong >= e["many_mistakes"] and n_wrong >= e["mistakes_share"] * n
        losing = loss >= e["min_loss_s"] and repeats >= e["repeat_share"] * of
        if (losing or many) and sigma is not None and sigma > limit and rm.brake_point is not None:
            now = typical_value("brake_point", ts, ms, c, cfg)
            add(CONSISTENCY, max(loss, 0.0), "brake_spread", -1, sigma - limit, sigma, limit,
                rm.brake_point - now if now is not None else 0.0)
            continue
        if many and rm.brake_point is not None:
            now = typical_value("brake_point", laps, ms_all, c, cfg)
            if now is not None:
                add(MISTAKES, float(np.mean(own)), "brake_point", -1, e["max_brake_step_m"], now, now - e["max_brake_step_m"], n_wrong / n)
                continue
        if not losing:
            if float(np.median(total[i][ok])) >= e["min_loss_s"]:
                seconds = float(np.median(total[i][ok]))
                gained = float(np.median((total[i - 1] - lost["previous"][i - 1])[ok])) if i else 0.0
                if gained < 0:
                    unclear.append(Unclear(c.name, seconds, "trade", -gained, corners[i - 1].name))
                else:
                    unclear.append(Unclear(c.name, seconds, "before" if np.median(lost["previous"][i][ok]) >= seconds / 2 else "unknown",
                                           before_name=corners[i - 1].name))
            continue
        exit_side = leaving > entry
        apex = int(np.clip(np.searchsorted(ref.d, rm.apex), 0, len(ref.d) - 1))
        apex_dv = float(np.median([(t.speed[apex] - ref.speed[apex]) * 3.6 for t in ts]))
        kind, _, _ = causes._why("exit" if exit_side else "entry", max(leaving, entry), ts, ms, ref, rm, c, apex_dv, thr)
        # time gained on entry and paid back later: the entry is too fast, whatever the throttle shows
        if exit_side and entry < 0 and apex_dv >= k["vmin_min_diff_kmh"] and kind in (C.LATE_THROTTLE, C.SLOW_THROTTLE):
            kind = C.TOO_FAST_IN
        if kind is C.TOO_FAST_IN and apex_dv < k["vmin_min_diff_kmh"]:
            kind = C.LATE_THROTTLE
        plan = None if kind in (C.STRAIGHT, C.ENTRY_OTHER, C.EXIT_OTHER) else _plan(kind, ts, ms, ref, rm, c, cfg)
        if plan is None and kind is C.EARLY_BRAKE:       # too few metres to aim at: the speed says more
            kind = C.OVER_SLOW
            plan = _plan(kind, ts, ms, ref, rm, c, cfg)
        if plan is None:                                 # inputs like the reference, or two numbers that disagree
            unclear.append(Unclear(c.name, loss, "straight" if kind is C.STRAIGHT else "unknown"))
            continue
        metric, direction, step, now, gap = plan
        add(kind.value, loss, metric, direction, step, now, now + direction * step, gap, exit_side)

    bad = []
    for j, t in enumerate(laps):
        where = [i for i in range(len(corners)) if wrong[i][j]]
        if where:
            bad.append(BadLap(t.meta.get("lap_number", j + 1), float(sum(total[i][j] for i in where)), tuple(corners[i].name for i in where)))
    to_fix = {t.name for t in found}                     # slower because of something already on the list
    unclear = [replace(u, reason="chain") if u.reason == "before" and u.before_name in to_fix else u for u in unclear]
    order = sorted(found, key=lambda t: -t.loss_s)[:e["max_topics"]]
    owners = {t.next_name for t in found if t.next_name}
    return order, sorted((u for u in unclear if u.name not in owners), key=lambda u: -u.loss_s), bad


def debrief(laps: list[LapTrace], ref: LapTrace, corners: list[CornerDef], cfg: dict,
            refuted: set[tuple[int, str]] = frozenset()) -> Debrief:
    """``laps``: all valid laps of the session, in order; ``ref`` may be one of them."""
    usual = track.typical(laps)
    laps = track.alike(laps, usual, cfg["setup"])
    times = [t.lap_time for t in laps]
    out = Debrief(len(laps), len(laps) >= cfg["engineer"]["min_laps"], min(times), float(np.median(times)), usual,
                  laps[0].meta.get("fuel"))
    others = [t for t in laps if t is not ref]
    if out.enough and len(others) >= cfg["engineer"]["min_clean_laps"]:
        out.topics, out.unclear, out.bad_laps = topics(others, ref, corners, cfg, refuted)
    return out


# --------------------------------------------------------------------------- was the engineer right?


@dataclass(frozen=True)
class Outcome:
    kind: str                          # "waiting" | "not_done" | "partly" | "track" | "fuel" | "confirmed" | "refuted" | "unclear"
    before: float | None = None        # the number the prediction was about
    after: float | None = None
    change_s: float | None = None
    noise_s: float | None = None
    laps: int = 0
    was: dict | None = None            # the track, for "track"
    now: dict | None = None
    unsure: bool = False

    @property
    def closed(self) -> bool:
        return self.kind in ("confirmed", "refuted", "unclear")


def judge(kind: str, metric: str, direction: int, step: float, corner: int, chained: bool, before: list[LapTrace], after: list[LapTrace],
          corners: list[CornerDef], cfg: dict) -> Outcome:
    """Did the driver do it, and was it worth it? Both groups of laps are measured with the same corners."""
    e = cfg["engineer"]
    if len(after) < e["min_laps"]:
        return Outcome("waiting", laps=len(after))
    i = next((i for i, c in enumerate(corners) if c.number == corner), None)
    if i is None:
        return Outcome("unclear", laps=len(after))
    c = corners[i]
    end = corners[i + 1].apex_d if chained and i + 1 < len(corners) else c.seg_end

    def look(laps):
        laps = [t for t in laps if t.d[-1] >= end - 1]
        ms = [lap_metrics(t, [c], cfg["metrics"], cfg["corners"]["smoothing_m"])[0] for t in laps]
        w = np.array([t.time_at(end) - t.time_at(c.seg_start) for t in laps])
        return laps, ms, w, mistakes(w, cfg) if len(w) else np.zeros(0, bool)

    was, now = track.typical(before), track.typical(after)
    before, after = track.matched(before, after, cfg["setup"])
    if min(len(before), len(after)) < e["min_clean_laps"]:
        return Outcome("track", laps=len(after), was=was, now=now)
    (b, mb, wb, xb), (a, ma, wa, xa) = look(before), look(after)
    if min(len(b), len(a)) < e["min_clean_laps"]:
        return Outcome("waiting", laps=len(a))
    if kind == CONSISTENCY:                              # only the spread counts: speed comes later
        last = cfg["metrics"]["consistency_last_n_laps"]
        x, y = spread(mb[-last:]), spread(ma[-last:])
        if x is None or y is None:
            return Outcome("waiting", laps=len(a))
        done = "confirmed" if y <= cfg["coaching"]["inconsistent_brake_std_m"] else \
            "partly" if x - y >= cfg["coaching"]["reinforcement_min_improvement_m"] else "not_done"
        return Outcome(done, x, y, laps=len(a))
    if kind == MISTAKES:
        x, y = float(xb.mean()), float(np.mean(wa > np.median(wb) + cfg["causes"]["mistake_s"]))
        return Outcome("confirmed" if y == 0 else "partly" if y <= x / 2 else "not_done", x, y, laps=len(a))
    keep = lambda laps, ms, w, x: ([t for t, g in zip(laps, x) if not g], [m for m, g in zip(ms, x) if not g], w[~x])
    (b, mb, wb), (a, ma, wa) = keep(b, mb, wb, xb), keep(a, ma, wa, xa)
    if min(len(b), len(a)) < e["min_clean_laps"]:
        return Outcome("waiting", laps=len(a))
    x, y = typical_value(metric, b, mb, c, cfg), typical_value(metric, a, ma, c, cfg)
    if x is None or y is None:
        return Outcome("unclear", x, y, laps=len(a))
    if (y - x) * direction < e["done_share"] * step:
        return Outcome("not_done", x, y, laps=len(a))
    timed = lambda laps, w: [replace(t, lap_time=float(s)) for t, s in zip(laps, w)]
    v: Verdict = verdict(timed(b, wb), timed(a, wa), {**cfg["setup"], "min_laps": e["min_clean_laps"], "min_change_s": e["min_change_s"]})
    kinds = {"better": "confirmed", "worse": "refuted", "unclear": "unclear", "fuel": "fuel"}
    return Outcome(kinds.get(v.kind, "waiting"), x, y, v.change_s, v.noise_s, len(a), unsure=v.unsure)
