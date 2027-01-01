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


# --------------------------------------------------------------------------- 3. an old outing added later


def test_an_old_outing_does_not_answer_a_trial():
    from coach_lmu import engineer as E
    from coach_lmu.live_pipeline import trial_status
    slow = tuple((i, 3, 15.0, -8.0) for i in range(1, 12) if i != 8)
    _analyze_session(str(record("today", drive(11, corner_offsets=slow), at=1_800_000_000)))
    db = Database(paths.database_path())
    view = E.load(db, CFG)
    key = view.key_id
    E.start(db, view, view.report.topics[0])
    res = _analyze_session(str(record("old", drive(11, seed=9), at=1_700_000_000)))
    view = E.load(db, CFG, key)
    assert view.trial is not None and view.outcome.kind == "waiting" and view.outcome.laps == 0 and view.just_closed is None
    assert trial_status(db, res[1].keys[0], CFG, {}).laps == len(res[1].keys[0].valid_laps)      # those of the live run only
    assert db.previous_advice(key, 1 << 62) == db.previous_advice(key, 99) and db.session(2)["recorded_at"] < db.session(1)["recorded_at"]
    assert {t.meta["session_id"] for t in db.prior_traces(key, 2)} == set()                  # nothing was driven before it
    assert {t.meta["session_id"] for t in db.prior_traces(key, 1)} == {2}
    _analyze_session(str(record("next", drive(11, seed=7), at=1_800_010_000)))
    assert E.load(db, CFG, key).just_closed["status"] == "confirmed"                         # the real answer still counts
    db.close()


def test_advice_to_praise_is_the_one_of_the_last_outing():
    for name, at in (("new", 1_800_000_000), ("old", 1_700_000_000)):
        _analyze_session(str(record(name, drive(6, seed=len(name) + at % 7), at=at)))
    db = Database(paths.database_path())
    key = db.progress_keys()[0]
    with db.conn:
        db.conn.execute("DELETE FROM advice_history")
        for sid in (1, 2):
            db.conn.execute("INSERT INTO advice_history (session_id, key_id, corner, kind, metric, baseline, direction, text, short, target, priority) "
                            "VALUES (?,?,?,?,?,?,?,?,?,?,?)", (sid, key, sid, "vmin", "vmin", 1.0, 1, "t", "s", 0.0, 1.0))
    assert [a["corner"] for a in db.previous_advice(key, 1 << 62)] == [1]
    db.close()


# --------------------------------------------------------------------------- 2. a recording that cannot be added

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from test_gui import _wait, _window, app  # noqa: E402,F401


def test_what_could_not_be_added_stays_in_the_list(app, monkeypatch):
    from coach_lmu import cli, recovery
    record("good", drive(2))
    record("bad", drive(2, seed=5))
    real = cli._analyze_session

    def analyze(ref):
        if "bad" in ref:
            raise sqlite3.IntegrityError("no")
        return real(ref)
    monkeypatch.setattr(cli, "_analyze_session", analyze)
    w = _window()
    w.show()
    w.find_lost()
    assert _wait(app, lambda: not w.busy) and len(w._lost) == 2
    w.add_lost()
    assert _wait(app, lambda: not w.busy)
    assert [x.path.name for x in w._lost] == ["session-bad.clmu"] and w.home.lost_card.isVisible()
    assert "Aggiunte 1" in w.status.text() and "IntegrityError" in (paths.data_dir() / "crash.log").read_text()
    assert [x.path.name for x in recovery.find()] == ["session-bad.clmu"]
    monkeypatch.setattr(cli, "_analyze_session", real)       # the next version can read it
    w.add_lost()
    assert _wait(app, lambda: not w.busy) and recovery.find() == [] and not w.home.lost_card.isVisible()


# --------------------------------------------------------------------------- 4 and 5. errors while driving


class _Audio:
    def start_voice(self, *a):
        pass

    def beep(self): pass
    def say(self, text): pass
    def set_volumes(self, beep, voice): pass


def _live(name, break_, late=False):
    """Drive a whole recording with something broken; what the driver saw, the log, the session."""
    from coach_lmu.live_pipeline import LiveSession
    from coach_lmu.ui.live_app import LiveController
    from coach_lmu.ui.live_panel import LivePanel
    from coach_lmu.ui.overlay import Overlay, OverlaySettings
    paths.ensure_dirs()
    ups, log = [], []
    sess = LiveSession(SyntheticSource(SyntheticScenario(laps=("out",))), load_defaults(), ups.append,
                       paths.recordings_dir() / f"session-{name}.clmu", None, analyze_fn=lambda ev: None, on_error=log.append)
    break_(sess)
    settings = OverlaySettings()
    overlay, panel = Overlay(settings), LivePanel(settings)
    ctl = LiveController(sess, overlay, panel, _Audio(), settings, None)
    sess.start()
    sess.acq.join(20)
    sess.join(10)
    for u in sorted(ups, key=lambda u: bool(u.alert) == late):      # the order between two threads is not fixed
        ctl.on_update(u)
    text = panel.status.text(), ctl._where()
    overlay.close()
    return ups, log, sess, text


def _fails_after(fn, n, exc, times=10**9):
    count = [0]

    def call(*a):
        count[0] += 1
        if n < count[0] <= n + times:
            raise exc
        return fn(*a)
    return call


@pytest.mark.parametrize("late", [False, True])
def test_a_full_disk_is_said_and_fills_no_memory(app, late):
    def broken(s):
        s.recorder.writer.write = _fails_after(s.recorder.writer.write, 500, OSError(28, "No space left on device"))
    ups, log, sess, (panel, hud) = _live(f"disk{late}", broken, late)
    assert isinstance(sess.recorder.error, OSError) and sess.recorder.events.qsize() == 0
    assert "Registrazione ferma" in panel and "Registrazione ferma" in hud
    assert len(log) == 1 and "No space left" in log[0]
    from coach_lmu.storage.recording import read_all
    assert len(read_all(sess.recording_path)[1]) == 500      # what was written before is still good


@pytest.mark.parametrize("times", [1, 10**9])
def test_a_bad_value_does_not_switch_off_the_coach(app, times):
    def broken(s):
        s.worker.coach.update = _fails_after(s.worker.coach.update, 300, ValueError("bad sample"), times)
    ups, log, sess, (panel, hud) = _live(f"hud{times}", broken)
    assert "HUD e beep possono sbagliare" in panel and "HUD e beep possono sbagliare" in hud
    assert len(log) == 1 and "bad sample" in log[0]          # once, not a hundred times a second
    assert [u.status.state.name for u in ups if u.status][-1] == "ENDED"
    if times == 1:
        assert sum(u.state is not None for u in ups) == sess.worker.samples > 310      # the unpaced source drops samples


# --------------------------------------------------------------------------- 8. the coach cannot start


def test_a_failed_start_is_explained_and_not_repeated_every_second(app, monkeypatch):
    from coach_lmu.core.autopilot import START, AutoRule, Presence
    tries = []

    def no_space(self, *a, **k):
        tries.append(1)
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(RecordingWriter, "__init__", no_space)
    w = _window(lambda: SyntheticSource(SyntheticScenario(laps=("out",))))
    w.show()
    w._watching, w.settings.auto_start = True, True
    on_track = dict(open=True, alive=True, driving=True, speed=50.0)
    for t in range(5):
        w._on_presence(Presence(float(t), **on_track))
    assert w.run is None and len(tries) == 1 and "spazio sul disco" in w.status.text() and w.home.start_btn.isEnabled()
    assert "No space left" in (paths.data_dir() / "crash.log").read_text()
    w._on_presence(Presence(10.0, open=True, alive=True, driving=True, in_pits=True))
    w._on_presence(Presence(11.0, **on_track))
    assert len(tries) == 2                                   # one more try at the next outing
    rule = AutoRule(CFG["auto"])
    assert rule.update(Presence(0.0, **on_track), False) == START


# --------------------------------------------------------------------------- 10. interrupted upgrade of the archive


def _archive(path, version):
    from coach_lmu.storage.db import MIGRATIONS
    c = sqlite3.connect(path)
    for script in MIGRATIONS[:version]:
        c.executescript(script)
    c.execute(f"PRAGMA user_version = {version}")
    c.commit()
    return c


def _schema(path):
    c = sqlite3.connect(path)
    out = sorted((r[0], " ".join((r[1] or "").split())) for r in c.execute("SELECT name, sql FROM sqlite_master"))
    c.close()
    return out


def test_an_interrupted_upgrade_starts_over(tmp_path, monkeypatch):
    from coach_lmu.storage import db as D
    _archive(tmp_path / "whole.db", len(D.MIGRATIONS)).close()
    real = D._statements
    for v in range(1, len(D.MIGRATIONS)):
        path = tmp_path / f"{v}.db"
        _archive(path, v).close()
        before = _schema(path)
        monkeypatch.setattr(D, "_statements", lambda s: [*real(s), "BROKEN"])          # stops after the changes
        with pytest.raises(sqlite3.OperationalError):
            Database(path)
        assert _schema(path) == before
        monkeypatch.setattr(D, "_statements", real)
        db = Database(path)
        assert db.schema_version == len(D.MIGRATIONS) and _schema(path) == _schema(tmp_path / "whole.db")
        db.close()


def test_two_threads_can_upgrade_together(tmp_path):
    errors = []

    def open_it(path):
        try:
            Database(path).close()
        except Exception as exc:
            errors.append(exc)
    for i in range(10):
        path = tmp_path / f"{i}.db"
        _archive(path, 9).close()
        threads = [threading.Thread(target=open_it, args=(path,)) for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    assert errors == []


# --------------------------------------------------------------------------- 7. two copies of the app


def test_only_one_copy_of_the_app(app, tmp_path, monkeypatch):
    import subprocess
    import sys
    from coach_lmu import gui
    code = ("import sys, time\nfrom pathlib import Path\nfrom coach_lmu.gui import only_one\n"
            f"lock = only_one(Path({str(tmp_path)!r}))\nprint(lock is not None, flush=True)\ntime.sleep(60)")
    other = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    try:
        assert other.stdout.readline().strip() == "True"
        assert gui.only_one(tmp_path) is None
        said = []
        monkeypatch.setattr(QtWidgets.QMessageBox, "information", lambda *a: said.append(a[2]))
        monkeypatch.setenv("COACH_LMU_DATA_DIR", str(tmp_path))
        hook = sys.excepthook
        assert gui.run_gui("synthetic") == 0 and "già aperto" in said[0]
        sys.excepthook = hook
    finally:
        other.kill()                                         # as after a crash: the lock is left behind
        other.wait()
    lock = gui.only_one(tmp_path)
    assert lock is not None
    lock.unlock()


# --------------------------------------------------------------------------- 11. files with mistakes


@pytest.mark.parametrize("text", ["x =", "[hud]\nbeep_volume = 'a'", "[nuovo]\na = 1", "\xff\xfe"])
def test_a_mistake_in_the_config_file_does_not_stop_the_app(text):
    from coach_lmu.config import config_problem, safe_config
    paths.ensure_dirs()
    f = paths.user_config_path()
    f.write_bytes(text.encode("latin-1"))
    assert config_problem(f) and safe_config(f) == load_defaults()
    assert _analyze_session(str(record("s", drive(2)))) is not None
    f.write_text("[hud]\nbeep_volume = 0.5")
    assert not config_problem(f) and safe_config(f)["hud"]["beep_volume"] == 0.5


@pytest.mark.parametrize("race", ['{"tank_l": 0}', '{"lap_s": NaN}', '{"hours": 1e9, "energy_pct": NaN}', '{"hours": "x", "stop_s": -5}', "3"])
def test_impossible_values_in_the_saved_plan(race):
    from coach_lmu import strategy
    from coach_lmu.core.strategy import Race, plan
    paths.ensure_dirs()
    (paths.data_dir() / "strategy.json").write_text(f'{{"race": {race}}}')
    r, _ = strategy.saved()
    assert plan(r) is not None and r == Race()


# --------------------------------------------------------------------------- 6. long races


def _pieces(events, size):
    return [events[i:i + size] for i in range(0, len(events), size)]


def test_laps_fed_a_piece_at_a_time_are_the_same_and_small():
    import numpy as np
    from coach_lmu.core.analysis import SessionLaps, analyze
    ev = [*drive(6), *drive(5, seed=5)]
    whole, laps = analyze(ev, CFG), SessionLaps(CFG)
    for part in _pieces(ev, 3000):
        laps.feed(part)
        laps.results()                                       # as after every lap: must not change what comes later
        assert sum(raw.n > 0 for raw in laps._split.laps) <= 1       # samples of the last finished lap only
    pieces = analyze(laps, CFG)
    assert pieces.rate_hz == whole.rate_hz and len(pieces.keys) == len(whole.keys)
    for a, b in zip(pieces.keys, whole.keys):
        assert [(x.label, x.lap_time, x.status, x.metrics) for x in a.laps] == [(x.label, x.lap_time, x.status, x.metrics) for x in b.laps]
        assert np.array_equal(a.reference.t, b.reference.t) and a.reference_source == b.reference_source


def test_the_live_coach_hands_over_what_it_was_told():
    from coach_lmu.live_pipeline import AnalysisWorker, make_analyze_fn
    ev = drive(6)
    whole = make_analyze_fn(CFG, None)(ev)
    fn = make_analyze_fn(CFG, None)
    for part in _pieces(ev, 5000):
        last = fn(part)
    assert (last.text, last.progress) == (whole.text, whole.progress)
    again = fn(drive(3, seed=5))                             # another session: the old laps are gone
    assert again.text == make_analyze_fn(CFG, None)(drive(3, seed=5)).text
    info = next(e for e in ev if isinstance(e, SessionInfo))
    assert AnalysisWorker._join([[1, 2], [info, 3], [4]]) == [info, 3, 4] and AnalysisWorker._join([[1], [2, 3]]) == [1, 2, 3]


def test_the_live_worker_keeps_no_old_samples(tmp_path):
    from coach_lmu.live_pipeline import LiveSession
    from coach_lmu.sources.replay import ReplaySource
    cfg = load_defaults()
    cfg["hud"]["live_queue_size"] = 10**6
    path = record("long", drive(5))
    got = []
    sess = LiveSession(ReplaySource(path), cfg, lambda u: None, None, None, analyze_fn=lambda ev: got.append(len(ev)))
    sess.start()
    sess.acq.join(30)
    deadline = time.time() + 30
    while sess.worker.is_alive() and time.time() < deadline:
        time.sleep(0.05)
    sess.join(10)
    assert len(got) >= 2 and len(sess.worker.history) < 9000         # less than a lap and a half


def test_two_recordings_in_the_same_second_have_two_names(monkeypatch):
    paths.ensure_dirs()
    monkeypatch.setattr(time, "strftime", lambda *_a: "session-20261230-170510")
    names = []
    for _ in range(3):
        names.append(paths.new_recording())
        names[-1].write_bytes(b"x")
    assert [p.stem[-8:] for p in names] == ["0-170510", "170510-2", "170510-3"]
