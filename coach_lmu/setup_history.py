"""Which setup was driven in which session, and what each change was worth (ADR-0018)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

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
        db.save_setup(session_id, key_id, s.ref, s.setup.to_json(), time.time())


@dataclass
class Trial:
    changes: list[Difference]
    verdict: Verdict


@dataclass
class _Run:
    setup: CarSetup
    laps: list = field(default_factory=list)             # valid laps of each session, in order


def trials(sessions: list[tuple], setups: dict[int, CarSetup], cfg: dict) -> list[Trial]:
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
    out = []
    for i, run in enumerate(runs):
        earlier = [(len(differences(r.setup, run.setup)), -j) for j, r in enumerate(runs[:i])]
        if not earlier or min(earlier)[0] == 0:
            continue
        base = runs[-min(earlier)[1]]
        out.append(Trial(differences(base.setup, run.setup), verdict(base.laps[-1], [t for x in run.laps for t in x], cfg)))
    return out
