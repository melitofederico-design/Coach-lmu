"""The coach starts and stops by itself (ADR-0025), says where the outing stands, and finds lost recordings."""

from __future__ import annotations

import os
import time

import pytest

from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.core.autopilot import START, STOP, AutoRule, Presence
from coach_lmu.live_pipeline import lap_progress, make_analyze_fn
from coach_lmu.sources.base import TelemetrySample
from coach_lmu.sources.lmu_watch import LmuWatch
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.sources.win32_shm import MappingNotFound
from lmu_fake import FakeLmu

CFG = load_defaults.__wrapped__()
BOX = dict(open=True, alive=True, driving=True, in_pits=True)
LANE = {**BOX, "speed": 16.0}
TRACK = {**LANE, "in_pits": False, "speed": 50.0}
STOPPED = {**TRACK, "speed": 0.0}
MONITOR = dict(open=True, alive=True)
PAUSE = {**TRACK, "alive": False}
CLOSED: dict = {}


def play(*steps, obey=True, rule=None, running=False):
    """steps: (what the game says, seconds). Returns [(second, action)] with the coach obeying."""
    rule, t, out = rule or AutoRule(CFG["auto"]), 0, []
    for state, seconds in steps:
        for _ in range(seconds):
            what = rule.update(Presence(float(t), **state), running)
            if what:
                out.append((t, what))
                running = (what == START) if obey else running
            t += 1
    return out


def test_an_ordinary_outing():
    assert play((BOX, 30), (LANE, 38), (TRACK, 600), (BOX, 60)) == [(30, START), (688, STOP)]


def test_two_outings_and_a_car_stopped_on_track():
    got = play((LANE, 10), (TRACK, 100), (STOPPED, 90), (TRACK, 50), (BOX, 40), (LANE, 30), (TRACK, 50), (MONITOR, 10))
    assert [w for _, w in got] == [START, STOP, START, STOP]
    assert got[1][0] == 270 and got[3][0] == 375


def test_a_pit_stop_does_not_end_a_race():
    race = lambda s: {**s, "race": True}
    assert play((race(TRACK), 100), (race(BOX), 90), (race(TRACK), 100), (race(MONITOR), 10)) == [(0, START), (295, STOP)]


def test_pause_and_closed_game():
    assert play((TRACK, 10), (PAUSE, 100), (TRACK, 10)) == [(0, START)]
    assert play((TRACK, 10), (CLOSED, 130)) == [(0, START), (130, STOP)]
    assert play((PAUSE, 300)) == [] == play((MONITOR, 100)) == play((CLOSED, 100))      # another tool keeps old data open


def test_what_the_driver_decides_wins():
    rule = AutoRule(CFG["auto"])
    assert play((BOX, 60), (LANE, 5), rule=rule, running=True) == []                    # started by hand in the garage
    assert play((TRACK, 100), rule=rule) == []                                          # ended by hand on track: no restart ...
    assert play((BOX, 5), (LANE, 5), rule=rule) == [(5, START)]                         # ... until the next exit


def test_the_glance_at_the_game():
    game = FakeLmu()
    t, v, si = game.player_telem, game._v, game.obj.scoring.scoringInfo
    views = []

    def opener():
        views.append(game.view())
        return views[-1]
    watch = LmuWatch(opener, clock=lambda: 5.0)
    si.mInRealtime, si.mSession, v.mInPits = True, 1, True
    t.mElapsedTime, t.mLocalVel.z = 10.0, -16.6
    assert not watch.read().alive                                                       # one glance says nothing about the clock
    t.mElapsedTime = 11.0
    assert watch.read() == Presence(5.0, True, True, True, True, pytest.approx(16.6), False)
    assert not watch.read().alive
    si.mSession, v.mControl, t.mElapsedTime = 10, 1, 12.0                               # race, the AI drives
    p = watch.read()
    assert p.race and not p.driving
    v.mControl, si.mInRealtime = 0, False
    assert not watch.read().driving
    assert all(x.closed for x in views)

    def absent():
        raise MappingNotFound(2, "absent")
    assert LmuWatch(absent, clock=lambda: 6.0).read() == Presence(6.0)


def test_progress_lap_by_lap():
    src = SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * 5, "invalid", "flying", "in")))
    out = []
    first = src.events.index(next(e for e in src.events if isinstance(e, TelemetrySample)))
    laps = analyze(src.events, CFG).keys[0].laps
    for n in [None, *range(8)]:
        if n is None:
            ev = src.events[:first + 300]
        else:
            cut = next(i for i, e in enumerate(src.events) if isinstance(e, TelemetrySample) and e.lap_number > laps[n].raw.lap_number)
            ev = src.events[:cut + 5]
        out.append(make_analyze_fn(CFG, None)(ev).progress)
    assert out[:5] == ["Uscita dai box: non conta", *[f"Riscaldamento: giro {i} di 4" for i in (1, 2, 3, 4)]]
    assert out[5] == "Giri validi: 0 di 5" and out[6] == "Giri validi: 1 di 5"
    assert out[7] == "Giri validi: 1 di 5 · ultimo scartato: non valido (track limits)" and out[8] == "Giri validi: 2 di 5"


def test_progress_adds_the_outing_before(tmp_path):
    from coach_lmu.storage.db import Database
    from test_warmup import _save
    ka = analyze(SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * 7, "in"))).events, CFG).keys[0]
    db = Database(":memory:")
    sid = _save(db, tmp_path / "a", ka)
    assert lap_progress(db, ka, CFG, None, {}).startswith("Giri validi: 6, bastano")    # 3 before, 3 now
    db.conn.execute("UPDATE sessions SET recorded_at='2020-01-01 10:00:00' WHERE id=?", (sid,))
    assert lap_progress(db, ka, CFG, None, {}).startswith("Giri validi: 3 di 5")
    db.close()


# --------------------------------------------------------------------------- the window

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from coach_lmu import recovery  # noqa: E402
from coach_lmu.cli import _analyze_session, main  # noqa: E402
from coach_lmu.storage import paths  # noqa: E402
from coach_lmu.storage.db import Database  # noqa: E402
from coach_lmu.storage.recording import RecordingWriter  # noqa: E402
from test_gui import _settings_file, _wait, _window, app  # noqa: E402,F401


class Game:
    """Scripted ``LmuWatch``."""
    state = BOX

    def read(self):
        return Presence(time.monotonic() * 60, **self.state)                            # one second counts as a minute


def test_the_window_drives_itself(app):
    laps = ("out", *["flying"] * 40)
    w = _window(lambda: SyntheticSource(SyntheticScenario(laps=laps), speed=25.0))
    w.settings.voice = False
    w.show()
    game = Game()
    w.watch(game)
    assert "parte quando esci dai box" in w.live_state.text()
    _wait(app, lambda: False, timeout=1.5)
    assert w.run is None
    game.state = LANE
    assert _wait(app, lambda: w.run is not None, timeout=5)
    assert "salvo tutto da solo" in w.status.text()
    assert _wait(app, lambda: "bastano" in w.home.live.progress.text(), timeout=40)
    assert "Giri validi" in w.run.overlay.elements["delta"].status_text
    game.state = BOX
    assert _wait(app, lambda: w.run is None and not w.busy and w.pages.currentIndex() == 6, timeout=60)
    assert _wait(app, lambda: w.engineer.view is not None and w.engineer.view.report is not None, timeout=30)
    assert w.engineer.view.report.enough                                                # the answer is already there
    w.home.controls.auto.click()
    assert _settings_file()["auto_start"] is False
    game.state = LANE
    _wait(app, lambda: False, timeout=2.5)
    assert w.run is None and w.live_state.text().endswith("Coach spento")


def test_old_sessions_without_laps_for_the_trends_are_offered(app):
    paths.ensure_dirs()
    path = paths.recordings_dir() / "session-old.clmu"
    src = SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying", "in")))
    w = RecordingWriter(path, {"app": "test"}, 1.0)
    for e in src.events:
        w.write(e)
    w.close()
    assert _analyze_session(str(path)) is not None
    db = Database(paths.database_path())
    with db.conn:
        db.conn.execute("DELETE FROM lap_traces")            # as saved by the first versions
    assert db.progress_keys() == []
    win = _window()
    win.show()
    win.find_lost()
    assert _wait(app, lambda: not win.busy) and [x.path.name for x in win._lost] == ["session-old.clmu"]
    win.go(2)                                                # the trends are open: they fill by themselves
    assert _wait(app, lambda: not win.busy) and win.progress.key_box.count() == 0
    win.add_lost()
    assert _wait(app, lambda: not win.busy and win.progress.key_box.count() == 1)
    assert recovery.find() == [] and len(db.sessions()) == 1
    db.close()


def test_lost_recordings_are_offered_and_added(app):
    for seed, name in ((1, "known"), (2, "lost"), (3, "unwanted")):
        path = paths.recordings_dir() / f"session-{name}.clmu"
        assert main(["record", "--source", "synthetic", "--laps", "2", "--seed", str(seed), "--out", str(path)]) == 0
        if name != "known":
            db = Database(paths.database_path())
            with db.conn:
                db.conn.execute("DELETE FROM sessions WHERE recording_path=?", (str(path.resolve()),))
            db.close()
        else:
            assert _analyze_session(str(path)) is not None
    (paths.recordings_dir() / "session-empty.clmu").write_bytes(b"")
    unwanted = paths.recordings_dir() / "session-unwanted.clmu"
    recovery.ignore([unwanted.name])
    lost = paths.recordings_dir() / "session-lost.clmu"
    os.utime(lost, (1_700_000_000, 1_700_000_000))
    w = _window()
    w.show()
    w.find_lost()
    assert _wait(app, lambda: not w.busy)
    assert w.home.lost_card.isVisible() and [x.path.name for x in w._lost] == ["session-lost.clmu"]
    assert "2 giri" in w.home.lost_note.text() or "3 giri" in w.home.lost_note.text()
    w.home.lost_add.click()
    assert _wait(app, lambda: not w.busy)
    t = w.sessions.table
    assert t.rowCount() == 2 and t.item(1, 1).text().startswith("14/11/2023") and not w.home.lost_card.isVisible()
    assert recovery.find() == [] and unwanted.exists()
