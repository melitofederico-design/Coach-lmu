"""The saved sessions are analysed again when the rules change (ADR-0029)."""

from __future__ import annotations

import time

import pytest

from coach_lmu import refresh as R
from coach_lmu.cli import _analyze_session
from coach_lmu.sources.base import ScoringSample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage import paths
from coach_lmu.storage.db import Database
from test_real_cases import _cut
from test_regressions import record


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_LMU_DATA_DIR", str(tmp_path))


def _old(monkeypatch, n=2):
    """Sessions as 0.20.0 saved them: the cancelled lap counts, no rules number."""
    from coach_lmu.core import laps
    with monkeypatch.context() as m:
        m.setattr(laps.RawLap, "counted", property(lambda s: True, lambda s, v: None), raising=False)
        for i in range(n):
            ev = SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * 6), seed=i + 1)).events
            assert _analyze_session(str(record(f"s{i}", _cut(ev, 4, True), 1_700_000_000 + i * 9000))) is not None
    db = Database(paths.database_path())
    with db.conn:
        db.conn.execute("UPDATE sessions SET rules = NULL")
        db.conn.execute("UPDATE laps SET invalidated = 0")
        db.conn.execute("INSERT INTO trials (key_id, session_id, corner, name, kind, metric, direction, step, current, chained,"
                        " phase, title, reason, action, prediction) VALUES ('k',1,1,'a','b','c',1,1,1,0,'p','t','r','a','p')")
    return db


def _dump(db):
    return [tuple(r) for t in ("sessions", "laps", "lap_traces", "trials", "corners") if db.conn.execute(
        "SELECT 1 FROM sqlite_master WHERE name = ?", (t,)).fetchone() for r in db.conn.execute(f"SELECT * FROM {t}")]


def test_the_cancelled_laps_leave_the_archive_and_a_copy_stays(monkeypatch):
    db = _old(monkeypatch)
    files = {p: p.read_bytes() for p in paths.recordings_dir().iterdir()}
    before, dump = [len(db.valid_laps(i)) for i in (1, 2)], _dump(db)
    steps = []
    res = R.refresh(step=lambda i, n: steps.append((i, n)))
    assert (res.sessions, res.removed, res.failed, res.finished) == (2, 2, [], True) and steps == [(1, 2), (2, 2)]
    assert [len(db.valid_laps(i)) for i in (1, 2)] == [n - 1 for n in before]
    assert [r["invalidated"] for r in db.laps(1)].count(1) == 1
    assert db.conn.execute("SELECT COUNT(*) FROM trials").fetchone()[0] == 1
    copy = Database(res.backup)
    assert _dump(copy) == dump
    copy.close()
    assert files == {p: p.read_bytes() for p in paths.recordings_dir().iterdir()}
    again = R.refresh()                                                    # only once
    assert again.sessions == 0 and again.backup is None
    db.close()


def test_it_stops_for_the_coach_and_goes_on_later(monkeypatch):
    db = _old(monkeypatch)
    seen = []
    first = R.refresh(stop=lambda: len(seen) == 1, step=lambda i, n: seen.append(i))
    assert first.sessions == 1 and not first.finished
    copy = first.backup.read_bytes()
    second = R.refresh()
    assert second.sessions == 1 and second.finished and second.backup.read_bytes() == copy
    assert not db.outdated_sessions()
    db.close()


def test_without_its_recording_a_session_stays_as_it_is(monkeypatch):
    db = _old(monkeypatch)
    n = len(db.valid_laps(1))
    (paths.recordings_dir() / "session-s0.clmu").unlink()
    res = R.refresh()
    assert res.sessions == 1 and not res.failed and len(db.valid_laps(1)) == n
    db.close()


def test_one_broken_recording_does_not_stop_the_others(monkeypatch):
    db = _old(monkeypatch)
    n = len(db.valid_laps(1))
    (paths.recordings_dir() / "session-s0.clmu").write_bytes(b"broken")
    log = []
    res = R.refresh(log=log.append)
    assert res.sessions == 1 and res.failed == ["session-s0.clmu"] and log and len(db.valid_laps(1)) == n
    db.close()


def test_without_the_copy_nothing_is_touched(monkeypatch):
    db = _old(monkeypatch, 1)
    dump = _dump(db)
    monkeypatch.setattr(R, "back_up", lambda db: (_ for _ in ()).throw(OSError("disco pieno")))
    with pytest.raises(OSError):
        R.refresh()
    assert _dump(db) == dump
    db.close()


def test_the_window_does_it_at_the_start_and_says_it(monkeypatch, qt_app):
    from test_autopilot import _wait, _window
    db = _old(monkeypatch)
    w = _window()
    w.show()
    w.refresh_archive()
    assert _wait(qt_app, lambda: not w.busy and w.home_result is not None)
    assert "Uscite ricalcolate: 2, tolti 2 giri" in w.status.text() and not db.outdated_sessions()
    w.close()
    w2 = _window()
    w2.refresh_archive()                                                   # nothing to do: only the latest session
    assert _wait(qt_app, lambda: not w2.busy and w2.home_result is not None)
    assert "ricalcolate" not in w2.status.text()
    w2.close()
    db.close()
