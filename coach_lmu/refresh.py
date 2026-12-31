"""Analyse the saved sessions again when the rules that choose the laps have changed (ADR-0029).

The recordings are the truth, the archive is what the rules made of them. A copy of the archive is taken first, and
kept. By date, because each session is compared with the ones before it.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from coach_lmu.storage import paths
from coach_lmu.storage.db import RULES, Database


@dataclass
class Refreshed:
    sessions: int = 0
    removed: int = 0                     # laps that no longer count
    failed: list[str] = field(default_factory=list)
    backup: Path | None = None
    finished: bool = True                # False: stopped half-way, it goes on at the next start


def backup_path() -> Path:
    return paths.data_dir() / f"coach-prima-delle-regole-{RULES}.db"


def back_up(db: Database) -> Path:
    """The archive as it was before these rules: never overwritten, and only complete under its final name."""
    path = backup_path()
    if not path.exists():
        part = path.with_suffix(".part")
        part.unlink(missing_ok=True)
        copy = sqlite3.connect(str(part))
        try:
            db.conn.backup(copy)
        finally:
            copy.close()
        part.replace(path)
    return path


def refresh(stop: Callable[[], bool] = lambda: False, step: Callable[[int, int], None] = lambda i, n: None,
            log: Callable[[str], object] = paths.append_crash_log) -> Refreshed:
    from coach_lmu.cli import _analyze_session
    from coach_lmu.core.session_summary import summarize
    from coach_lmu.core.fitted import corrected, elected, observe
    from coach_lmu.storage.recording import RecordingError, RecordingReader
    out = Refreshed()
    db = Database(paths.database_path())
    try:
        todo = [r for r in db.outdated_sessions() if Path(r["recording_path"]).exists()]
        if not todo:
            return out
        out.backup = back_up(db)                             # if this fails nothing is touched
        votes = Counter()
        for row in todo:                                     # first of all: a later outing can name the tyres of an earlier one
            if stop():
                out.finished = False
                return out
            try:
                with RecordingReader(Path(row["recording_path"])) as events:
                    observe(events, votes)
            except (OSError, RecordingError):
                pass                                         # reported below
        db.save_compounds(elected(votes))
        for i, row in enumerate(todo):
            if stop():
                out.finished = False
                break
            step(i + 1, len(todo))
            sid = row["id"]
            try:
                before = db.valid_laps(sid)
                res = _analyze_session(str(sid))
                if res is None:
                    raise ValueError(f"sessione {sid}: registrazione non leggibile")
                with RecordingReader(Path(row["recording_path"])) as events:
                    summary = summarize(corrected(events, db.compounds()))
                db.replace_laps(sid, summary.laps)
                if res[1].keys and summary.sessions:
                    db.rename_compound(sid, {ka.key.as_id() for ka in res[1].keys}, summary.sessions[0].front_compound)
                out.sessions += 1
                out.removed += len(before - db.valid_laps(sid))
            except Exception:                                # one that fails does not stop the others
                import traceback
                log(traceback.format_exc())
                out.failed.append(Path(row["recording_path"]).name)
        return out
    finally:
        db.close()
