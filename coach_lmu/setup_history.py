"""Which setup was driven in which session, and what each change was worth (ADR-0018)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from coach_lmu.core.laps import counted
from coach_lmu.core import balance as B
from coach_lmu.core import heat, track
from coach_lmu.core.carsetup import CarSetup, Difference, differences, same_car, same_track
from coach_lmu.core.reference import RefKey
from coach_lmu.core.setup import Verdict, verdict
from coach_lmu.sources.lmu_setups import SavedSetup, saved_setups


def for_car(key: RefKey, saved: list[SavedSetup]) -> list[SavedSetup]:
    """The driver's files for this car, those of this track first."""
    mine = [s for s in saved if same_car(key.vehicle, s.setup.car)]
    return sorted(mine, key=lambda s: not same_track(key.track, s.folder))


def guess(key: RefKey, saved: list[SavedSetup], used: list) -> SavedSetup | None:
    """The game does not say which setup is loaded: the one saved since last time, else the same as last time."""
    here = [s for s in for_car(key, saved) if same_track(key.track, s.folder)]
    last = used[-1] if used else None
    if last is not None and not any(s.modified > last["taken_at"] for s in here):
        return next((s for s in saved if s.ref == last["ref"]), None)
    return here[0] if here else None


def note_setup(db, session_id: int, key: RefKey, recording: Path, cfg: dict) -> None:
    key_id = key.as_id()
    used = db.setups_used(key_id)
    if any(r["session_id"] == session_id for r in used):
        return
    if time.time() - recording.stat().st_mtime > cfg["snapshot_within_min"] * 60:
        return                                           # an old recording: the files may have changed since
    s = guess(key, saved_setups(), [r for r in used if r["session_id"] < session_id])
    if s is not None:
        db.save_setup(session_id, key_id, s.ref, s.setup.to_json(), time.time(), s.raw)


def keep_files(db, key_id: str, saved: list[SavedSetup]) -> None:
    """Sessions noted before the files were kept: take the file now, while it still holds the same values."""
    for r in db.setups_used(key_id):
        if r["raw"] is None:
            s = next((s for s in saved if s.ref == r["ref"]), None)
            if s is not None and s.raw and not differences(CarSetup.from_json(r["data"]), s.setup):
                db.keep_setup_file(r["session_id"], key_id, s.raw)


@dataclass
class Trial:
    changes: list[Difference]
    verdict: Verdict
    effect: list[tuple[str, float, float]] = field(default_factory=list)     # phase, extra steering before, after
    before_session: int = 0
    after_sessions: list[int] = field(default_factory=list)
    heat: tuple[float, ...] | None = None                # Celsius per wheel, after minus before


@dataclass
class _Run:
    setup: CarSetup
    laps: list = field(default_factory=list)             # valid laps of each session, in order
    sids: list[int] = field(default_factory=list)        # those sessions


def effect(before: list, after: list, corners: list, cfg: dict) -> list[tuple[str, float, float]]:
    """The change in extra steering, on the corners both groups of laps have and with one common formula."""
    if min(len(before), len(after)) < cfg["min_laps"] or (model := B.fit([*before, *after], cfg)) is None:
        return []
    a, b = (B.levels(B.measure(x, corners, model, cfg), cfg) for x in (before, after))
    out = []
    for phase in (*B.PHASES, "fast"):
        both = sorted(a.get(phase, {}).keys() & b.get(phase, {}).keys())
        if len(both) >= 2:
            out.append((phase, sum(a[phase][c] for c in both) / len(both), sum(b[phase][c] for c in both) / len(both)))
    return out


def _compare(a: CarSetup, b: CarSetup, before: list, after: list, cfg: dict, corners: list, balance_cfg: dict | None) -> Trial:
    changes = differences(a, b)
    # with another steering lock the same steering means another angle
    same_lock = all(d.field != "CONTROLS.SteerLock" for d in changes)
    return Trial(changes, verdict(before, after, cfg),
                 effect(*track.matched(before, after, cfg), corners, balance_cfg) if balance_cfg and same_lock else [])


@dataclass
class BestLap:
    """The driver's fastest valid lap for a key, and the setup kept from its session."""

    session_id: int
    when: str                                            # UTC, as stored
    lap_time: float
    fuel: float | None
    track: dict                                          # of that lap
    now: dict                                            # usual one of the latest session
    track_changed: bool                                  # too different to compare that session with the latest
    is_last: bool                                        # driven in the latest session
    ref: str = ""
    setup: CarSetup | None = None                        # None: that session was recorded without it
    raw: bytes | None = None                             # the file, when it was kept
    since: Trial | None = None                           # from that setup to the latest one, when both are known

    def saved_later(self, s: SavedSetup) -> bool:
        """The file was saved after that session, so its values may not be the ones of that lap."""
        return s.modified > datetime.fromisoformat(self.when).replace(tzinfo=timezone.utc).timestamp()


def best_lap(sessions: list[tuple], setups: dict[int, CarSetup], refs: dict[int, str], cfg: dict, corners: list = (),
             balance_cfg: dict | None = None) -> BestLap | None:
    laps_of = [(t.lap_time, sid, when, t, laps) for sid, when, laps in sessions for t in laps]
    if not laps_of:
        return None
    lap_time, sid, when, lap, laps = min(laps_of, key=lambda x: x[:2])
    last, _, now = sessions[-1]
    laps, now = counted(laps), counted(now)              # the record can be a warm-up lap, the comparison cannot
    then_ok = [len(x) for x in track.matched(laps, now, cfg)]
    changed = sid != last and then_ok[0] < min(len(laps), cfg["min_laps"])
    out = BestLap(sid, when, lap_time, lap.meta.get("fuel"), track.of(lap), track.typical(now), changed, sid == last, refs.get(sid, ""), setups.get(sid))
    if out.setup is not None and not out.is_last and last in setups:
        out.since = _compare(out.setup, setups[last], laps, now, cfg, corners, balance_cfg)
    return out


def add_heat(found: list[Trial], stint_of, cfg: dict) -> None:
    """What each change did to the tyres. ``stint_of(session id)`` gives a stint, () if there is none."""
    for tr in reversed(found):                           # the latest first: reading old recordings is rationed
        if tr.verdict.kind != "track":                   # another track temperature warms the tyres by itself
            tr.heat = heat.change(stint_of(tr.before_session), max((stint_of(s) for s in tr.after_sessions), key=len), cfg)


def trials(sessions: list[tuple], setups: dict[int, CarSetup], cfg: dict, corners: list = (),
           balance_cfg: dict | None = None) -> list[Trial]:
    """One trial per setup not driven before, against the most similar one driven earlier (the latest, if equal).

    So going back and trying something else is compared with the setup the driver went back to.
    """
    runs: list[_Run] = []
    for sid, _, laps in sessions:
        s = setups.get(sid)
        if s is None:
            continue
        if not runs or differences(runs[-1].setup, s):
            runs.append(_Run(s))
        runs[-1].laps.append(laps)
        runs[-1].sids.append(sid)
    out = []
    for i, run in enumerate(runs):
        earlier = [(len(differences(r.setup, run.setup)), -j) for j, r in enumerate(runs[:i])]
        if not earlier or min(earlier)[0] == 0:
            continue
        base = runs[-min(earlier)[1]]
        after = [t for x in run.laps for t in x]
        # the latest session with that setup on a track like this one, if there is one
        n = next((n for n in reversed(range(len(base.laps))) if len(track.matched(base.laps[n], after, cfg)[0]) >= cfg["min_laps"]),
                 len(base.laps) - 1)
        tr = _compare(base.setup, run.setup, base.laps[n], after, cfg, corners, balance_cfg)
        tr.before_session, tr.after_sessions = base.sids[n], list(run.sids)
        out.append(tr)
    return out
