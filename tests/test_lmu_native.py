import pytest

from coach_lmu.sources import lmu_layout as L
from coach_lmu.sources.base import ScoringSample, SessionInfo, SourceState, SourceStatus, TelemetrySample
from coach_lmu.sources.lmu_native import LmuNativeSource
from coach_lmu.sources.lmu_reader import LmuReader
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.sources.win32_shm import MappingNotFound
from lmu_fake import PLAYER_ID, FakeLmu, FakeView


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def make_source(views, clock, waiter=None, **kw):
    """views: list consumed by the opener; MappingNotFound entries simulate an absent game."""
    def opener():
        v = views.pop(0) if views else MappingNotFound(2, "absent")
        if isinstance(v, Exception):
            raise v
        return v
    src = LmuNativeSource(open_view=opener, open_waiter=(lambda: waiter) if waiter else None,
                          monotonic=clock, clock_ns=lambda: 42, **kw)
    src.open()
    return src


def strip(e):
    e = type(e)(**{k: getattr(e, k) for k in e.__slots__})
    e.host_ns = 0
    return e


def test_stream_through_lmu_layout_equals_synthetic():
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=20.0))
    fake, clock = FakeLmu(), Clock()
    info = next(e for e in syn.events if isinstance(e, SessionInfo))
    fake.write_session(info)
    src = make_source([fake.view()], clock)
    got = src.read()
    assert [e.state for e in got] == [SourceState.CONNECTED]
    out = []
    for ev in syn.events:
        if isinstance(ev, TelemetrySample):
            fake.write_telemetry(ev)
            clock.t += 0.01
            out += src.read()
        elif isinstance(ev, ScoringSample):
            fake.write_scoring(ev)
    out += src.read()                     # picks up the scoring written after the last frame
    sessions = [e for e in out if isinstance(e, SessionInfo)]
    assert len(sessions) == 1
    s = sessions[0]
    assert (s.track_name, s.vehicle_name, s.vehicle_class, s.front_compound, s.game_version) == (
        info.track_name, info.vehicle_name, info.vehicle_class, info.front_compound, 1234)
    assert s.track_length == pytest.approx(info.track_length)
    tel = [strip(e) for e in out if isinstance(e, TelemetrySample)]
    expected = [strip(e) for e in syn.events if isinstance(e, TelemetrySample)]
    assert tel == expected
    sco = [e for e in out if isinstance(e, ScoringSample)]
    assert len(sco) == sum(isinstance(e, ScoringSample) for e in syn.events)
    assert sco[-1].lap_dist == pytest.approx([e for e in syn.events if isinstance(e, ScoringSample)][-1].lap_dist)


def test_no_duplicate_samples_without_new_frame():
    fake, clock = FakeLmu(), Clock()
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=1.0))
    fake.write_telemetry(next(e for e in syn.events if isinstance(e, TelemetrySample)))
    src = make_source([fake.view()], clock)
    src.read()
    first = src.read()
    again = src.read()
    assert sum(isinstance(e, TelemetrySample) for e in first) == 1
    assert not any(isinstance(e, TelemetrySample) for e in again)


def test_witness_retries_when_writer_lands_mid_copy():
    fake = FakeLmu()
    fake.player_telem.mElapsedTime = 1.0
    telem_row = L.OFF_TELEM_INFO + L.SIZE_TELEM * 1
    hits = {"n": 0}

    def writer(offset, size):
        # the game writes a new frame while we copy the player's row, once
        if offset == telem_row and size == L.SIZE_TELEM and hits["n"] == 0:
            hits["n"] += 1
            fake.player_telem.mElapsedTime = 1.01
    reader = LmuReader(fake.view(on_read=writer))
    snap = reader.snapshot()
    assert snap.retries == 1 and snap.telem.mElapsedTime == 1.01


def test_persistently_incoherent_reads_emit_nothing():
    fake = FakeLmu()
    def writer(offset, size):
        fake.player_telem.mElapsedTime += 0.01
    reader = LmuReader(fake.view(on_read=writer), max_retries=3)
    assert reader.snapshot() is None
    assert reader.incoherent_reads == 1


def test_player_found_by_id_when_header_index_is_wrong():
    fake = FakeLmu()
    fake.obj.telemetry.playerVehicleIdx = 0          # points at the AI car
    fake.obj.telemetry.telemInfo[1].mElapsedTime = 5.0
    reader = LmuReader(fake.view())
    snap = reader.snapshot()
    assert snap.telem_index == 1 and snap.header_telem_index == 0
    assert snap.telem.mID == PLAYER_ID == snap.vehicle.mID
    assert reader.id_mismatches == 1


def test_absent_buffer_reports_once_then_connects():
    fake, clock = FakeLmu(), Clock()
    src = make_source([MappingNotFound(2, "x"), MappingNotFound(2, "x"), fake.view()], clock,
                      reconnect_interval_s=2.0)
    first = src.read()
    assert first[0].state == SourceState.CONNECTING and "Enable Plugins" in first[0].message
    clock.t = 1.0
    assert src.read() == []                          # not yet time to retry
    clock.t = 2.0
    assert src.read() == []                          # retried, still absent, no repeated message
    clock.t = 4.0
    assert src.read()[0].state == SourceState.CONNECTED


def test_wrong_mapping_size_is_an_error():
    fake, clock = FakeLmu(), Clock()
    small = FakeView(fake.buf[:1000])
    src = make_source([small], clock)
    ev = src.read()
    assert ev[0].state == SourceState.ERROR and src.finished


def test_stale_then_game_closed_then_back():
    fake, clock = FakeLmu(), Clock()
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=1.0))
    samples = [e for e in syn.events if isinstance(e, TelemetrySample)]
    views = [fake.view(), fake.view(), MappingNotFound(2, "closed"), fake.view()]
    src = make_source(views, clock, stale_timeout_s=2.0, reconnect_interval_s=2.0)
    src.read()                                        # CONNECTED
    fake.write_telemetry(samples[0]); src.read()
    clock.t = 2.5                                     # no new frames
    assert [e.state for e in src.read() if isinstance(e, SourceStatus)] == [SourceState.STALE]
    clock.t = 4.6                                     # recheck: mapping still there -> stay STALE
    assert [e for e in src.read() if isinstance(e, SourceStatus)] == []
    assert src.state == SourceState.STALE
    clock.t = 6.7                                     # recheck: game gone
    ev = src.read()
    assert [e.state for e in ev] == [SourceState.DISCONNECTED] and src.state == SourceState.CONNECTING
    clock.t = 9.0                                     # game back
    ev = src.read()
    assert ev[0].state == SourceState.CONNECTED
    fake.write_telemetry(samples[1])
    clock.t = 9.01
    ev = src.read()
    assert any(isinstance(e, TelemetrySample) for e in ev)


def test_stale_recovers_when_frames_resume():
    fake, clock = FakeLmu(), Clock()
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=1.0))
    samples = [e for e in syn.events if isinstance(e, TelemetrySample)]
    src = make_source([fake.view()], clock, stale_timeout_s=2.0, reconnect_interval_s=10.0)
    src.read()
    fake.write_telemetry(samples[0]); src.read()
    clock.t = 3.0; src.read()
    assert src.state == SourceState.STALE
    fake.write_telemetry(samples[1]); clock.t = 3.01
    ev = src.read()
    assert ev[0].state == SourceState.CONNECTED and isinstance(ev[-1], TelemetrySample)


def test_no_player_vehicle_goes_stale_with_reason():
    fake, clock = FakeLmu(), Clock()
    fake.obj.telemetry.playerHasVehicle = False
    src = make_source([fake.view()], clock, stale_timeout_s=1.0)
    src.read(); src.read()
    clock.t = 1.5
    ev = src.read()
    assert ev[-1].state == SourceState.STALE and "nessuna auto" in ev[-1].message


def test_game_closed_with_buffer_held_open_says_so():
    fake, clock = FakeLmu(), Clock()
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=1.0))
    src = make_source([fake.view()], clock, stale_timeout_s=1.0)
    src.read()
    fake.write_telemetry(next(e for e in syn.events if isinstance(e, TelemetrySample))); src.read()
    fake.set_events("SME_UNINIT_APPLICATION")
    clock.t = 1.5
    ev = src.read()
    assert ev[-1].state == SourceState.STALE and "LMU si è chiuso" in ev[-1].message


def test_session_change_emits_new_session_info():
    fake, clock = FakeLmu(), Clock()
    syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=1.0))
    samples = [e for e in syn.events if isinstance(e, TelemetrySample)]
    src = make_source([fake.view()], clock)
    src.read()
    fake.write_telemetry(samples[50]); clock.t = 0.01
    a = src.read()
    fake.obj.scoring.scoringInfo.mSession = 2
    fake.write_telemetry(samples[0]); clock.t = 0.02     # clock restarted
    b = src.read()
    assert sum(isinstance(e, SessionInfo) for e in a) == 1
    infos = [e for e in b if isinstance(e, SessionInfo)]
    assert len(infos) == 1 and infos[0].session == 2
    assert isinstance(b[-1], TelemetrySample) or isinstance(b[-1], ScoringSample)


def test_frame_waiter_is_used():
    class Waiter:
        calls = 0
        def wait(self, timeout_s):
            Waiter.calls += 1
            assert timeout_s <= 0.01
            return True
        def close(self):
            pass
    fake, clock = FakeLmu(), Clock()
    src = make_source([fake.view()], clock, waiter=Waiter())
    ev = src.read()
    assert "eventi di frame" in ev[0].message
    src.read()
    assert Waiter.calls == 1


def test_close_releases_handles():
    fake, clock = FakeLmu(), Clock()
    view = fake.view()
    src = make_source([view], clock)
    src.read()
    src.close()
    assert view.closed and src.state == SourceState.DISCONNECTED
