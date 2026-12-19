import itertools

from coach_lmu.sources.base import SourceState, SourceStatus, TelemetrySample
from coach_lmu.sources.replay import ReplaySource
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage.recording import RecordingWriter


def _strip(events):
    out = []
    for e in events:
        if isinstance(e, SourceStatus):
            continue
        e = type(e)(**{k: getattr(e, k) for k in e.__slots__})
        e.host_ns = 0
        out.append(e)
    return out


def _record(tmp_path, scenario):
    src = SyntheticSource(scenario)
    path = tmp_path / "r.clmu"
    with RecordingWriter(path, {"app": "test"}) as w:
        for e in src.events:
            w.write(e)
    return src, path


def test_replay_reproduces_recorded_stream(tmp_path):
    src, path = _record(tmp_path, SyntheticScenario(laps=("flying", "flying")))
    replay = ReplaySource(path, batch=300)
    replay.open()
    events = list(replay.iter_all())
    replay.close()
    assert events[0].state == SourceState.CONNECTED
    assert events[-1].state == SourceState.ENDED
    assert _strip(events) == _strip(src.events)


def test_replay_twice_identical(tmp_path):
    _, path = _record(tmp_path, SyntheticScenario(laps=("flying",)))
    runs = []
    for _ in range(2):
        r = ReplaySource(path)
        r.open()
        runs.append(_strip(r.iter_all()))
        r.close()
    assert runs[0] == runs[1]


def test_realtime_pacing_with_fake_clock(tmp_path):
    _, path = _record(tmp_path, SyntheticScenario(laps=("flying",)))
    now = [0.0]
    r = ReplaySource(path, speed=1.0, clock=lambda: now[0])
    r.open()
    first = r.read()
    tel = [e for e in first if isinstance(e, TelemetrySample)]
    assert len(tel) == 1                       # only t0 is due at wall time 0
    now[0] = 0.5
    tel = [e for e in r.read() if isinstance(e, TelemetrySample)]
    assert len(tel) == 50                      # 0.01 .. 0.50 s
    now[0] = 0.5
    assert [e for e in r.read() if isinstance(e, TelemetrySample)] == []
    now[0] = 2.0
    r.speed = 2.0                              # speed changes apply immediately
    tel = [e for e in r.read() if isinstance(e, TelemetrySample)]
    assert tel[-1].elapsed_time == 4.0


def test_truncated_recording_replays_valid_part(tmp_path):
    _, path = _record(tmp_path, SyntheticScenario(laps=("flying",)))
    path.write_bytes(path.read_bytes()[:-1000])
    r = ReplaySource(path)
    r.open()
    events = list(r.iter_all())
    assert r.truncated
    assert events[-1].state == SourceState.ENDED and "truncated" in events[-1].message
