"""Found by the audit of 0.35.0: late beeps after a frozen window, and threads that one error switched off for good."""

from __future__ import annotations

import queue
import time

import pytest

from coach_lmu.coaching.live_coach import Say
from coach_lmu.config import load_defaults
from coach_lmu.core.live import Beep
from coach_lmu.live_pipeline import LiveSession, LiveUpdate
from coach_lmu.sources.base import SessionInfo, SourceState, SourceStatus, TelemetrySample
from coach_lmu.sources.runner import AcquisitionThread
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from lmu_fake import FakeLmu
from test_lmu_native import Clock, make_source

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from coach_lmu.storage import paths  # noqa: E402
from coach_lmu.ui.live_app import LiveController  # noqa: E402
from coach_lmu.ui.overlay import OverlaySettings  # noqa: E402
from test_autopilot import BOX, LANE, Game  # noqa: E402
from test_gui import _wait, _window, app  # noqa: E402,F401


# --------------------------------------------------------------------------- B1. the window freezes


class Ear:
    voice_status = ""

    def __init__(self):
        self.beeps, self.said = [], []

    def beep(self, kind="brake"): self.beeps.append(kind)
    def say(self, text): self.said.append(text)
    def start_voice(self, *_a): pass
    def set_volumes(self, *_a): pass


def _controller():
    sess = LiveSession(SyntheticSource(SyntheticScenario(laps=("out",))), load_defaults(), lambda u: None, None, None,
                       analyze_fn=lambda ev: None)
    ear = Ear()
    return LiveController(sess, None, None, ear, OverlaySettings(), None), ear, sess


def _at(age_s, **kw):
    now = time.perf_counter_ns() - int(age_s * 1e9)
    beeps = (Beep(1, 100.0, 100.0, now),) if kw.pop("beep", False) else ()
    return LiveUpdate(None, beeps, born_ns=now, **kw)


def test_a_beep_of_before_the_freeze_never_sounds(app):
    ctl, ear, _ = _controller()
    ctl.post(_at(0.0, beep=True))
    time.sleep(0.5)                                          # the window does nothing for half a second
    ctl.post(_at(0.0, beep=True))
    app.processEvents()
    assert ear.beeps == ["brake"] and ctl.beeps == 1 and ctl.late == 1


def test_a_short_delay_does_not_silence_the_beep(app):
    ctl, ear, _ = _controller()
    ctl.on_update(_at(0.05, beep=True))                      # inside the 50 ms of the brief, and still before the point
    ctl.on_update(LiveUpdate(None, (Beep(1, 0.0, 0.0, 0),)))         # age unknown
    assert len(ear.beeps) == 2 and ctl.late == 0


def test_late_words_are_dropped_but_the_pit_wall_says_it_again(app):
    ctl, ear, sess = _controller()
    ctl.on_update(_at(2.0, says=[Say("Curva 3, frena dopo.", "cue", 3)]))
    ctl.on_update(_at(2.0, says=[Say("Box alla fine di questo giro.", "wall", 0)]))
    ctl.on_update(_at(2.0, says=[Say("Benzina per 3 giri.", "race", 0)]))
    assert ear.said == [] and ctl.late == 3
    sess.worker._event(SourceStatus(SourceState.STALE, "x"))         # the live thread takes them back
    assert sess.worker.coach.wall == ["Box alla fine di questo giro."]
    assert [p.text for p in sess.worker.coach.pending] == ["Benzina per 3 giri."]
    ctl.on_update(_at(0.1, says=[Say("Box.", "wall", 0)]))
    assert ear.said == ["Box."]


def test_every_update_of_the_live_thread_says_when_it_was_born():
    ups = []
    sess = LiveSession(SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=5.0)), load_defaults(), ups.append,
                       None, None, analyze_fn=lambda ev: None)
    sess.start()
    sess.acq.join(20)
    sess.join(10)
    states = [u for u in ups if u.state is not None]
    assert states and all(u.born_ns == u.state.host_ns > 0 for u in states)


def test_after_a_freeze_the_hud_jumps_to_now_but_never_stops(app):
    from types import SimpleNamespace
    ctl, _, _ = _controller()
    shown = []
    ctl.overlay = SimpleNamespace(show_state=shown.append)
    old = time.perf_counter_ns() - int(3e9)
    for _ in range(300):
        ctl.on_update(LiveUpdate(SimpleNamespace(host_ns=old), born_ns=old))
    assert 1 <= len(shown) < 50                              # the backlog is not drawn one by one
    now = SimpleNamespace(host_ns=time.perf_counter_ns())
    ctl.on_update(LiveUpdate(now, born_ns=now.host_ns))
    assert shown[-1] is now


# --------------------------------------------------------------------------- B2. one bad read


class Shaky(SyntheticSource):
    """Fails at the calls in ``bad``."""
    bad = range(20, 23)
    n = 0

    def read(self):
        self.n += 1
        if self.n in self.bad:
            raise ValueError("bad read")
        return super().read()


def _acquire(source, **kw):
    q, log = queue.Queue(), []
    acq = AcquisitionThread(source, [q], on_error=log.append, **kw)
    acq.start()
    acq.join(30)
    return acq, [q.get_nowait() for _ in range(q.qsize())], log


def test_a_few_bad_reads_lose_nothing_else():
    def drive():
        return SyntheticScenario(laps=("flying",), abrupt_end_after_s=20.0)
    whole = _acquire(SyntheticSource(drive(), speed=40.0))[1]
    acq, events, log = _acquire(Shaky(drive(), speed=40.0))
    assert acq.error is None and acq.read_errors == 3
    assert len(events) == len(whole) and not any(isinstance(e, SourceStatus) and e.state == SourceState.ERROR for e in events)
    assert len(log) == 1 and "bad read" in log[0]            # once, not at every try


def test_a_source_that_never_works_again_is_given_up():
    src = Shaky(SyntheticScenario(laps=("flying",)), speed=40.0)
    src.bad = range(20, 10**9)
    acq, events, log = _acquire(src, give_up_s=0.5)
    assert isinstance(acq.error, ValueError) and events[-1].state == SourceState.ERROR and len(log) == 1
    assert src.n < 100                                       # it waits between the tries


def test_it_can_be_stopped_while_it_fails():
    src = Shaky(SyntheticScenario(laps=("flying",)), speed=40.0)
    src.bad = range(1, 10**9)
    acq = AcquisitionThread(src, [queue.Queue()], give_up_s=60.0)
    acq.start()
    time.sleep(0.3)
    acq.stop()
    acq.join(3)
    assert not acq.is_alive()


@pytest.mark.parametrize("where", ["session_from", "scoring_from"])
def test_a_bad_read_does_not_lose_the_start_of_the_session(monkeypatch, where):
    from coach_lmu.sources import lmu_native
    fake, clock = FakeLmu(), Clock()
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=1.0))
    samples = [e for e in syn.events if isinstance(e, TelemetrySample)]
    src = make_source([fake.view()], clock)
    src.read()
    fake.write_session(next(e for e in syn.events if isinstance(e, SessionInfo)))
    fake.write_telemetry(samples[1])
    real = getattr(lmu_native, where)
    monkeypatch.setattr(lmu_native, where, lambda *a: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        src.read()
    monkeypatch.setattr(lmu_native, where, real)
    fake.write_telemetry(samples[2])
    clock.t = 0.01
    assert sum(isinstance(e, SessionInfo) for e in src.read()) == 1
    fake.write_telemetry(samples[3])
    clock.t = 0.02
    assert not any(isinstance(e, SessionInfo) for e in src.read())


# --------------------------------------------------------------------------- B3. the coach that starts by itself


class Team:
    fails, reads = 0, 0

    def read(self):
        self.reads += 1
        if self.fails:
            self.fails -= 1
            raise ValueError("bad team")
        from coach_lmu.sources.team_watch import TeamView
        return TeamView()


class BadGame(Game):
    fails = 0

    def read(self):
        if self.fails:
            self.fails -= 1
            raise RuntimeError("bad glance")
        return super().read()


def test_the_watch_survives_an_error_and_says_it_while_it_lasts(app):
    w = _window(lambda: SyntheticSource(SyntheticScenario(laps=("out", "flying")), speed=25.0))
    w.settings.voice, w.watch_every_s = False, 0.05
    w.show()
    game, team = BadGame(), Team()
    game.state, game.fails, team.fails = BOX, 1, 1
    w.watch(game, team)
    assert _wait(app, lambda: team.reads > 3, timeout=5)     # the team too is looked at again
    assert "non riesco" not in w.live_state.text()           # one error is not worth a word
    game.fails = 10**9
    assert _wait(app, lambda: "non riesco a leggere LMU" in w.live_state.text(), timeout=5)
    assert w.home.start_btn.isEnabled()
    game.fails = 0
    assert _wait(app, lambda: "parte quando esci dai box" in w.live_state.text(), timeout=5)
    game.state = LANE
    assert _wait(app, lambda: w.run is not None, timeout=5)  # and the coach starts
    log = (paths.data_dir() / "crash.log").read_text()
    assert log.count("bad glance") <= 4 and log.count("RuntimeError: bad glance") == 2 and log.count("ValueError: bad team") == 1
    w.run.stop()
    assert _wait(app, lambda: w.run is None and not w.busy, timeout=30)
