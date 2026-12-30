"""Reads what the strategy page needs: consumption from the recordings, the plan typed in by the driver."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from coach_lmu.core.analysis import _common, track_id
from coach_lmu.core.lico import Measured, measure, use_by_lap
from coach_lmu.core.pitstop import Passage, Stops, measure_stops, passages
from coach_lmu.core.rain import Tyres, compare
from coach_lmu.core.reference import RefKey
from coach_lmu.core.strategy import Race
from coach_lmu.storage import paths
from coach_lmu.storage.recording import RecordingError, RecordingReader


@dataclass
class StrategyView:
    keys: list[str]
    key_id: str = ""
    measured: Measured | None = None
    stops: Stops | None = None
    tyres: Tyres | None = None             # slicks and wets compared on the water


def _passages(db, cfg: dict, track: str) -> list[Passage]:
    """Every recording at this track is read once, then the archive remembers."""
    out = []
    for s in db.sessions():
        text = s["stops"]
        if text is None and s["track_name"] == track:
            try:
                with RecordingReader(Path(s["recording_path"])) as events:
                    new = [p.as_dict() for p in passages(events, cfg)]
            except (OSError, RecordingError):
                continue
            db.save_stops(s["id"], new)
            text = json.dumps(new)
        out += [Passage(**p) for p in json.loads(text or "[]")]
    return out


def load(db, cfg: dict, key_id: str = "") -> StrategyView:
    """Not for the GUI thread: it reads whole recordings."""
    keys = db.progress_keys()
    if not keys:
        return StrategyView([])
    key_id = key_id if key_id in keys else keys[0]
    k = RefKey.from_id(key_id)
    tyres = compare(db.laps_with_water(k.vehicle, k.track, k.track_length_m, cfg["rain"]["trusted_from"]), cfg["rain"])
    sessions = []
    for sid, _, laps in reversed(db.traces_by_session(key_id)[-cfg["lico"]["last_sessions"]:]):
        try:
            with RecordingReader(Path(db.session(sid)["recording_path"])) as events:
                uses, most = use_by_lap(events)
        except (OSError, RecordingError):
            continue                                         # moved or deleted
        if uses:
            sessions.insert(0, (laps, uses, most))
    if not sessions:
        return StrategyView(keys, key_id, tyres=tyres)
    flat = iter(_common([t for laps, _, _ in sessions for t in laps]))
    sessions = [([next(flat) for _ in laps], uses, most) for laps, uses, most in sessions]
    corners = db.corner_map(track_id(RefKey.from_id(key_id))) or []
    key, laps = RefKey.from_id(key_id), [t for laps, _, _ in sessions for t in laps]
    stops = measure_stops(_passages(db, cfg["strategy"], key.track), key.vehicle, key.track, laps[-cfg["lico"]["last_laps"]:], cfg["strategy"])
    return StrategyView(keys, key_id, measure(sessions, corners, cfg["lico"]), stops, tyres)


def with_stops(r: Race, s: Stops | None) -> Race:
    """A drive-through does not say what standing still costs: it only corrects a smaller number."""
    from dataclasses import replace
    if s is None:
        return r
    if s.lost_s > 0 and (s.complete or r.stop_s < s.lost_s):
        r = replace(r, stop_s=float(round(s.lost_s)))
    if s.tyre_s > 0:
        r = replace(r, tyre_s=float(round(s.tyre_s)))
    full = s.refuel_s(r.tank_l, r.fuel_l / r.tank_l, r.energy_pct / 100)
    return replace(r, refuel_s=float(round(full))) if full > 0 else r


def with_measured(r: Race, m: Measured, s: Stops | None = None) -> Race:
    from dataclasses import replace
    r = replace(r, lap_s=round(m.lap_s, 1), fuel_l=round(m.fuel_l, 2), energy_pct=round(m.energy * 100, 2), tank_l=round(m.full_l, 1))
    if m.lico is not None and m.lico.save > 0 and m.lico.cost_s > 0:
        r = replace(r, lico_save_pct=round(m.lico.save * 100, 1), lico_cost_s=round(m.lico.cost_s, 2))
    return with_stops(r, s)


def _file() -> Path:
    return paths.data_dir() / "strategy.json"


def saved() -> tuple[Race, str]:
    """The plan as it was left, and the car and track whose numbers the driver changed by hand."""
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return Race.load(data["race"]), str(data.get("by_hand", ""))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return Race(), ""


def save(r: Race, by_hand: str) -> None:
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps({"race": r.as_dict(), "by_hand": by_hand}, indent=1, ensure_ascii=False), encoding="utf-8")
