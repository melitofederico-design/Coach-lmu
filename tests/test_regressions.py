"""Bugs found by the check of 30 December 2026: each one failed before its fix."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from dataclasses import replace

import pytest

from coach_lmu.cli import _analyze_session
from coach_lmu.config import load_defaults
from coach_lmu.sources.base import SessionInfo, TelemetrySample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage import paths
from coach_lmu.storage.db import Database
from coach_lmu.storage.recording import RecordingWriter

CFG = load_defaults()


def drive(n=5, **kw):
    return SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * n), **kw)).events


def record(name, events, at=None):
    paths.ensure_dirs()
    path = paths.recordings_dir() / f"session-{name}.clmu"
    w = RecordingWriter(path, {"app": "test"}, 1.0)
    for e in events:
        w.write(e)
    w.close()
    if at is not None:
        os.utime(path, (at, at))
    return path


# --------------------------------------------------------------------------- 1. session restarted in the game


def test_a_session_that_starts_again_keeps_every_lap():
    first, again = drive(5), drive(4, seed=5)
    assert [e.session for e in [*first, *again] if isinstance(e, SessionInfo)] == [1, 1]
    res = _analyze_session(str(record("restarted", [*first, *again])))
    assert res is not None
    db = Database(paths.database_path())
    assert len(db.laps(res[0])) == 9 and {r["game_session"] for r in db.laps(res[0])} == {1, 101}
    key = db.progress_keys()[0]
    traces = db.traces_by_session(key, warm=True)[0][2]
    alone = sum(len(k.valid_laps) for k in _analyze_session(str(record("a", first)))[1].keys)
    alone += sum(len(k.valid_laps) for k in _analyze_session(str(record("b", again)))[1].keys)
    assert len(traces) == alone
    db.close()


def test_three_starts_have_three_numbers():
    from coach_lmu.core.laps import split_laps
    from coach_lmu.core.session_summary import summarize
    ev = [e for s in (1, 2, 3) for e in drive(2, seed=s)]
    assert sorted({r.game_session for r in split_laps(ev)}) == [1, 101, 201] == sorted({r.session for r in summarize(ev).laps})
    info = next(e for e in ev if isinstance(e, SessionInfo))
    assert {r.game_session for r in split_laps([info, *drive(2)])} == {1}        # announced twice, driven once


def test_a_lap_numbered_anew_is_not_counted_twice():
    path = record("r", [*drive(4), *drive(4, seed=5)])
    sid = _analyze_session(str(path))[0]
    db = Database(paths.database_path())
    n = db.conn.execute("SELECT COUNT(*) FROM lap_traces").fetchone()[0]
    with db.conn:                                            # as the first versions saved the laps after the restart
        db.conn.execute("DELETE FROM lap_traces WHERE game_session = 1")
        db.conn.execute("UPDATE lap_traces SET game_session = 1, lap_number = lap_number + 50")
    assert _analyze_session(str(path))[0] == sid
    assert db.conn.execute("SELECT COUNT(*) FROM lap_traces").fetchone()[0] == n
    db.close()


# --------------------------------------------------------------------------- 9. consumption after a restart


def test_consumption_of_every_lap_after_a_restart():
    from coach_lmu.core.lico import use_by_lap
    from test_strategy import with_fuel
    uses, _ = use_by_lap([*with_fuel(drive(4), lambda lap: 2.4), *with_fuel(drive(4, seed=5), lambda lap: 3.0)])
    assert uses[(1, 2)].fuel_l == pytest.approx(2.4, abs=0.05) and uses[(101, 2)].fuel_l == pytest.approx(3.0, abs=0.05)
