"""Session analysis: laps -> reference -> corners -> metrics -> ideal -> trajectory. Pure.

Inputs are the recorded events plus, optionally, valid laps of earlier
sessions (``prior``, already resampled, per reference key) and stored corner
maps (per track). Nothing here touches files, the database or Qt.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Callable, Iterable

import numpy as np

from coach_lmu.core import lap_filter
from coach_lmu.core.causes import Cause, find as find_causes
from coach_lmu.core.corners import CornerDef, detect_corners, match_corners
from coach_lmu.core.lap_filter import LapStatus
from coach_lmu.core.laps import CHANNELS, LapSplitter, LapTrace, RawLap, lap_time_of, rebuild_distance, resample
from coach_lmu.core.metrics import CornerMetrics, lap_metrics, std_or_none
from coach_lmu.core.reference import (
    BrakingEstimate,
    IdealLap,
    RefKey,
    Trajectory,
    braking_estimate,
    conditions_of,
    confidence,
    corner_bounds,
    ideal_lap,
    inside_offset,
    trajectory,
)
from coach_lmu.core.rivals import RIVAL_LABEL, choose_rival, fuel_band, is_lighter, step_targets, trace_of
from coach_lmu.sources.base import Event, RivalLap


@dataclass
class LapResult:
    raw: RawLap
    status: LapStatus
    key: RefKey
    trace: LapTrace | None = None
    metrics: list[CornerMetrics] = field(default_factory=list)
    delta_ref: float | None = None          # lap time - reference lap time
    is_reference: bool = False

    @property
    def label(self) -> str:
        return f"S{self.raw.game_session} giro {self.raw.lap_number}"

    @property
    def lap_time(self) -> float:
        return self.trace.lap_time if self.trace is not None else self.raw.lap_time

    @property
    def valid(self) -> bool:
        return self.status.valid


@dataclass
class CornerSummary:
    corner: CornerDef
    ref: CornerMetrics
    n_laps: int
    brake_point_mean: float | None
    brake_point_std: float | None          # last N valid laps
    vmin_mean: float | None
    vmin_std: float | None
    vmin_best: float | None
    loss_vs_ref: float | None              # mean segment time lost vs reference (s)
    loss_vs_ideal: float | None
    ideal_segment_time: float | None
    inside_at_apex: float | None           # mean offset towards the inside at the apex (m)
    confidence: float
    estimate: BrakingEstimate | None
    rival: bool = False                    # ``ref`` is another driver's lap
    cause: Cause | None = None             # where the time lost is born


@dataclass
class KeyAnalysis:
    key: RefKey
    laps: list[LapResult]                  # this session, all laps with this key
    reference: LapTrace | None
    reference_source: str                  # "questa sessione" / "sessione #N"
    corners: list[CornerDef]
    ideal: IdealLap | None
    ideal_labels: list[str]
    corner_summaries: list[CornerSummary]
    trajectory: Trajectory | None
    n_valid_session: int
    n_valid_total: int
    enough_laps: bool                      # >= min_valid_laps: advice and estimates allowed
    top_corners: list[int]                 # corner numbers, most time lost first
    comparison: LapResult | None           # best valid session lap that is not the reference
    prior_used: int
    own_best: LapTrace | None = None       # the driver's best valid lap (the reference, unless a rival is followed)
    rival: bool = False                    # the reference is a faster lap of another car of the same model
    own_lighter: LapTrace | None = None    # the driver's own faster lap, set with clearly less fuel than now
    lighter: LapTrace | None = None        # a faster lap not followed: that car had clearly less fuel
    targets: list[tuple[float | None, float | None]] | None = None   # per corner: braking point and Vmin to aim at
    gas_targets: list[float | None] | None = None   # per corner: return to the throttle, never far from the driver's own

    @property
    def valid_laps(self) -> list[LapResult]:
        return [lap for lap in self.laps if lap.valid and lap.trace is not None]

    @property
    def warm_up_laps(self) -> list[LapResult]:
        """Good laps that count only as lap times, not for the braking points."""
        return [lap for lap in self.laps if lap.status.reasons == [lap_filter.WARM_UP] and lap.trace is not None]


@dataclass
class SessionAnalysis:
    keys: list[KeyAnalysis]
    rate_hz: float
    total_laps: int
    rivals: dict[str, list[LapTrace]] = field(default_factory=dict)   # key id -> fastest other car per fuel band

    def by_key(self, key: RefKey) -> KeyAnalysis | None:
        return next((k for k in self.keys if k.key == key), None)


def key_of(raw: RawLap, cfg: dict) -> RefKey:
    info = raw.info
    return RefKey(
        vehicle=info.vehicle_model or info.vehicle_name,
        track=info.track_name,
        track_length_m=int(round(raw.track_length)),
        conditions=conditions_of(raw.raining, raw.wetness, cfg["conditions"]),
        compound=info.front_compound,
    )


def track_id(key: RefKey) -> str:
    return f"{key.track}|{key.track_length_m}"


def _common(traces: list[LapTrace]) -> list[LapTrace]:
    n = min(len(tr.d) for tr in traces)
    if all(len(tr.d) == n for tr in traces):
        return traces
    out = []
    for tr in traces:
        kw = {name: getattr(tr, name)[:n] for name in ("d", "t", "speed", "throttle", "brake", "clutch",
                                                       "steering", "gear", "rpm", "x", "y", "z", "yaw_rate")}
        out.append(replace(tr, **kw))
    return out


PriorSource = dict[str, list[LapTrace]] | Callable[[str], list[LapTrace]] | None
CornerSource = dict[str, list[CornerDef]] | Callable[[str], list[CornerDef]] | None


def _lookup(source, key: str) -> list:
    if source is None:
        return []
    return source(key) if callable(source) else source.get(key, [])


class SessionLaps:
    """The laps of a session, fed a piece at a time. Of a finished lap only the resampled trace is kept:
    a six-hour race is two million samples."""

    def __init__(self, cfg: dict, seen: dict | None = None) -> None:
        self.cfg = cfg
        self.seen: dict[str, dict[int, LapTrace]] = seen if seen is not None else {}      # fastest other cars
        self._split = LapSplitter()
        self._done: list[tuple[RawLap, lap_filter.LapStatus, LapTrace | None, int, float, np.ndarray]] = []

    def feed(self, events: Iterable[Event]) -> None:
        laps = self._split.laps
        for ev in events:
            if isinstance(ev, RivalLap):
                self._rival(ev)
                continue
            n = len(laps)
            self._split.feed(ev)
            if len(laps) != n:
                while len(self._done) < len(laps) - 1:       # the last one still waits for its time
                    lap = self._examine(laps[len(self._done)])
                    raw = lap[0]
                    laps[len(self._done)] = small = replace(raw, **{c: raw.t[:0] for c in (*CHANNELS, "in_pit", "anchors_t",
                                                                                           "anchors_d", "distance")})
                    self._done.append((small, *lap[1:]))

    def _rival(self, ev: RivalLap) -> None:
        k = RefKey(ev.vehicle_model, ev.track_name, int(round(ev.track_length)),
                   conditions_of(ev.raining, ev.avg_path_wetness, self.cfg["conditions"]), ev.compound).as_id()
        bands = self.seen.setdefault(k, {})
        band = fuel_band(ev.fuel)
        if band not in bands or ev.lap_time < bands[band].lap_time:
            bands[band] = trace_of(ev)

    def _examine(self, raw: RawLap) -> tuple:
        raw.distance = rebuild_distance(raw)
        status, trace = lap_filter.examine(raw, self.cfg["lap_filter"]), None
        if raw.closed:
            trace = resample(raw, self.cfg["resample"]["step_m"], self.cfg["resample"]["edge_fill_m"])
            trace.meta["fuel"] = raw.fuel
            trace.meta["track"] = raw.track_meta()
        return raw, status, trace, raw.n, lap_time_of(raw), np.diff(raw.t)

    def results(self) -> tuple[list[LapResult], float]:
        """Every lap so far, the one under way included, and the telemetry rate."""
        last, now = self._split.laps[len(self._done):], self._split.open_lap()
        every = self._done + [self._examine(raw) for raw in [*last, *([now] if now is not None else [])]]
        rate = lap_filter.rate_of([gaps for *_, gaps in every])
        f = self.cfg["lap_filter"]
        out = [LapResult(raw, lap_filter.with_rate(status, n, seconds, f, rate), key_of(raw, self.cfg), trace)
               for raw, status, trace, n, seconds, _ in every]
        lap_filter.mark_warm_up([(r.raw.game_session, r.status) for r in out], f["warmup_laps"], out[0].raw.lap_number if out else 0)
        return out, rate


def analyze(events: Iterable[Event] | SessionLaps, cfg: dict, prior: PriorSource = None,
            stored_corners: CornerSource = None, rivals: PriorSource = None,
            follow_fastest: bool = False) -> SessionAnalysis:
    """``prior``: valid laps of earlier sessions per ``RefKey.as_id()``;
    ``stored_corners``: corner map per ``track_id`` (dicts or lookup functions);
    ``rivals``: laps of other cars from earlier sessions, per key. With ``follow_fastest`` the reference is
    the fastest of them (these events included) when it beats the driver's own best lap with comparable fuel."""
    laps = events if isinstance(events, SessionLaps) else SessionLaps(cfg)
    if laps is not events:
        laps.feed(events)
    results, rate = laps.results()
    seen = laps.seen

    keys: list[RefKey] = []
    for r in results:
        if r.key not in keys:
            keys.append(r.key)
    out = [_analyze_key(k, [r for r in results if r.key == k], cfg, _lookup(prior, k.as_id()),
                        _lookup(stored_corners, track_id(k)),
                        list(seen.get(k.as_id(), {}).values()) + list(_lookup(rivals, k.as_id()))
                        if follow_fastest else []) for k in keys]
    return SessionAnalysis(out, rate, len(results), {k: list(b.values()) for k, b in seen.items()})


def _analyze_key(key: RefKey, laps: list[LapResult], cfg: dict, prior: list[LapTrace],
                 stored: list[CornerDef], rivals: list[LapTrace]) -> KeyAnalysis:
    valid = [lap for lap in laps if lap.valid and lap.trace is not None]
    candidates = [lap.trace for lap in valid] + list(prior)
    empty = KeyAnalysis(key, laps, None, "", [], None, [], [], None, len(valid), len(candidates),
                        False, [], None, len(prior))
    if not candidates:
        return empty
    # the fuel of the valid laps; before the first one, of the laps driven so far
    fuels = [r.raw.fuel for r in valid if r.raw.fuel is not None] or [r.raw.fuel for r in laps
                                                                      if r.raw.fuel is not None][-1:]
    own_fuel, max_lighter = float(np.median(fuels)) if fuels else None, cfg["rivals"]["max_lighter_fuel"]
    # a lap driven on fumes is not the driver's reference either, when the car is heavier now
    comparable = [i for i, tr in enumerate(candidates) if not is_lighter(tr, own_fuel, max_lighter)]
    comparable = comparable or list(range(len(candidates)))
    fastest = min(range(len(candidates)), key=lambda i: candidates[i].lap_time)
    best_i = min(comparable, key=lambda i: candidates[i].lap_time)
    own_lighter = candidates[fastest] if candidates[fastest].lap_time < candidates[best_i].lap_time else None
    choice = choose_rival(rivals, candidates[best_i].lap_time, own_fuel, max_lighter)
    rival = choice.trace
    candidates = _common(candidates + ([rival] if rival is not None else []))
    if rival is not None:
        rival = candidates.pop()
    for lap, tr in zip(valid, candidates):
        lap.trace = tr
    prior = candidates[len(valid):]
    own_best = ref = candidates[best_i]
    ref_source = "questa sessione" if best_i < len(valid) else ref.label
    if rival is not None:
        ref, ref_source = rival, f"{RIVAL_LABEL} · {choice.note}"
    elif best_i < len(valid):
        valid[best_i].is_reference = True
    mcfg, ccfg = cfg["metrics"], cfg["corners"]
    corners = detect_corners(ref, ccfg)
    corners = match_corners(corners, stored, ccfg["renumber_match_tolerance_m"], ref)

    # metrics for every lap that can be resampled (invalid laps too: shown, never used as reference)
    n_ref = len(ref.d)
    for lap in laps:
        if lap.trace is not None and len(lap.trace.d) >= n_ref:
            lap.trace = _common([lap.trace, ref])[0] if len(lap.trace.d) != n_ref else lap.trace
            lap.metrics = lap_metrics(lap.trace, corners, mcfg, ccfg["smoothing_m"])
            lap.delta_ref = lap.trace.lap_time - ref.lap_time
    ref_metrics = lap_metrics(ref, corners, mcfg, ccfg["smoothing_m"])
    prior_metrics = [lap_metrics(tr, corners, mcfg, ccfg["smoothing_m"]) for tr in prior]

    own_metrics = (lap_metrics(own_best, corners, mcfg, ccfg["smoothing_m"]) if rival is not None else ref_metrics)
    targets = gas_targets = None
    if rival is not None:
        own = prior_metrics + [lap.metrics for lap in valid if lap.metrics]
        targets = [step_targets(rm, [m[i] for m in own], cfg["rivals"], cfg["braking_margin"]["max_shift_m"])
                   for i, rm in enumerate(ref_metrics)]
        gas_targets = [_gas_target(rm.throttle_on, [m[i].throttle_on for m in own], cfg["braking_margin"]["max_shift_m"])
                       for i, rm in enumerate(ref_metrics)]

    bounds = corner_bounds(corners, ref)
    pool = [candidates[i] for i in comparable]
    ideal = ideal_lap(pool, bounds, cfg["reference"]["ideal_junction_max_dv_kmh"])
    ideal_labels = [pool[p.lap].label for p in ideal.pieces] if ideal else []

    # track width envelope: valid laps only (pit lane and track-limit laps would widen it)
    traj = trajectory(candidates, ref)
    offsets_by_lap = {id(lap): off for lap, off in zip(valid, traj.offsets)}

    n_valid_total = len(candidates)
    enough = n_valid_total >= cfg["reference"]["min_valid_laps"]
    last_n = mcfg["consistency_last_n_laps"]
    session_valid = [lap for lap in valid if lap.metrics]
    compare = [lap for lap in session_valid if not lap.is_reference]
    causes = find_causes([lap.trace for lap in compare], [lap.metrics for lap in compare], ref, ref_metrics, corners,
                         {**cfg["coaching"], **cfg["causes"]})
    summaries = []
    for ci, c in enumerate(corners):
        recent = [lap.metrics[ci] for lap in session_valid[-last_n:]]
        all_m = [lap.metrics[ci] for lap in session_valid] + [pm[ci] for pm in prior_metrics] + [own_metrics[ci]]
        b_std = std_or_none([m.brake_point for m in recent])
        ideal_seg = None
        if ideal is not None:
            ideal_seg = float(np.interp(c.seg_end, ref.d, ideal.t) - np.interp(c.seg_start, ref.d, ideal.t))
        for lap in laps:
            if lap.metrics:
                m = lap.metrics[ci]
                # a lap with gaps (out lap, partial lap) has no segment time: no delta, no crash
                ok = m.segment_time is not None and ref_metrics[ci].segment_time is not None
                m.delta_ref = m.segment_time - ref_metrics[ci].segment_time if ok else None
                m.delta_ideal = (m.segment_time - ideal_seg
                                 if m.segment_time is not None and ideal_seg is not None else None)
        losses = [lap.metrics[ci].delta_ref for lap in compare if lap.metrics[ci].delta_ref is not None]
        losses_i = [lap.metrics[ci].delta_ideal for lap in compare if lap.metrics[ci].delta_ideal is not None]
        apex_i = int(np.clip(np.searchsorted(ref.d, c.apex_d), 0, n_ref - 1))
        inside = [inside_offset(float(offsets_by_lap[id(lap)][apex_i]), c) for lap in session_valid
                  if id(lap) in offsets_by_lap]
        vmins = [m.vmin_kmh for m in all_m if m.vmin_kmh is not None]
        summaries.append(CornerSummary(
            corner=c, ref=ref_metrics[ci], n_laps=len(session_valid),
            brake_point_mean=_mean([m.brake_point for m in recent]), brake_point_std=b_std,
            vmin_mean=_mean([m.vmin_kmh for m in recent]), vmin_std=std_or_none([m.vmin_kmh for m in recent]),
            vmin_best=max(vmins) if vmins else None,
            loss_vs_ref=_mean(losses), loss_vs_ideal=_mean(losses_i), ideal_segment_time=ideal_seg,
            inside_at_apex=_mean(inside),
            confidence=confidence(n_valid_total, b_std, cfg["reference"], cfg["coaching"]["inconsistent_brake_std_m"]),
            estimate=braking_estimate(c.number, own_metrics[ci], all_m, cfg["braking_margin"]) if enough else None,
            rival=rival is not None, cause=causes[ci],
        ))
    ranked = sorted((s for s in summaries if s.loss_vs_ref is not None), key=lambda s: -s.loss_vs_ref)
    top = [s.corner.number for s in ranked[: cfg["report"]["top_corners"]]]
    comparison = min(compare, key=lambda lap: lap.trace.lap_time) if compare else None
    return KeyAnalysis(key, laps, ref, ref_source, corners, ideal, ideal_labels, summaries, traj,
                       len(valid), n_valid_total, enough, top, comparison, len(prior),
                       own_best, rival is not None, own_lighter, choice.lighter, targets, gas_targets)


def _gas_target(rival: float | None, own: list[float | None], step_m: float) -> float | None:
    """The other driver's point, at most ``step_m`` before the mean of the driver's laps."""
    mine = _mean(own)
    return None if rival is None or mine is None else max(rival, mine - step_m)


def _mean(values: list[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return float(np.mean(vals)) if vals else None
