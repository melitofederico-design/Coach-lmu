"""Laps missing from the archive: recordings that never became a session, and sessions saved before the laps
were kept for the trends. Found at start, added only if the driver says so."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from coach_lmu.core.session_summary import summarize
from coach_lmu.storage import paths
from coach_lmu.storage.db import Database
from coach_lmu.storage.recording import RecordingError, RecordingReader


@dataclass(frozen=True)
class Lost:
    path: Path
    laps: int
    track: str
    when: datetime                     # local time


def _seen_file() -> Path:
    return paths.data_dir() / "recordings-seen.json"


def _seen() -> set[str]:
    """Up to 0.21.0 the file was a plain list, and recordings that could not be added ended up in it too: what it holds is
    looked at once more, and offered again if there are laps to recover."""
    try:
        return set(json.loads(_seen_file().read_text(encoding="utf-8"))["seen"])
    except (OSError, ValueError, TypeError, KeyError):
        return set()


def ignore(names: list[str]) -> None:
    """Do not offer them again. The files stay where they are."""
    if names:
        _seen_file().write_text(json.dumps({"seen": sorted(_seen() | set(names))}, indent=1), encoding="utf-8")


def find(skip: Path | None = None) -> list[Lost]:
    """``skip``: the recording under way."""
    db = Database(paths.database_path())
    try:
        old = {Path(s["recording_path"]).name for s in db.sessions_without_traces()}
        known = {Path(s["recording_path"]).name for s in db.sessions()} - old
    finally:
        db.close()
    known |= _seen() | ({skip.name} if skip else set())
    lost, empty = [], []
    for path in sorted(paths.recordings_dir().glob("*.clmu")):
        if path.name in known:
            continue
        try:
            with RecordingReader(path) as events:
                s = summarize(events)
        except (OSError, RecordingError):
            continue
        timed = sum(lap.lap_time > 0 for lap in s.laps)
        if s.sessions and timed:
            lost.append(Lost(path, timed, s.sessions[0].track_name, datetime.fromtimestamp(path.stat().st_mtime)))
        else:
            empty.append(path.name)
    ignore(empty)                                            # nothing to recover: not read again at every start
    return lost
