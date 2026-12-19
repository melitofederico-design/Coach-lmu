import pytest

from coach_lmu.sources.base import SourceState, SourceStatus
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage.recording import (
    RecordingError, RecordingReader, RecordingWriter, read_all,
)


@pytest.fixture(scope="module")
def events():
    return SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=20.0)).events


def write(path, events):
    with RecordingWriter(path, {"app": "test"}) as w:
        for e in events:
            w.write(e)
    return path


def test_roundtrip_is_exact(tmp_path, events):
    path = write(tmp_path / "a.clmu", events)
    info, back = read_all(path)
    assert info.header == {"app": "test"}
    assert not info.truncated
    assert back == events


def test_refuses_overwrite(tmp_path, events):
    path = write(tmp_path / "a.clmu", events[:5])
    with pytest.raises(RecordingError):
        RecordingWriter(path, {})


@pytest.mark.parametrize("cut", [1, 7, 50])
def test_truncated_tail_is_recovered(tmp_path, events, cut):
    path = write(tmp_path / "a.clmu", events)
    data = path.read_bytes()
    path.write_bytes(data[:-cut])                           # simulated crash mid-write
    info, back = read_all(path)
    assert info.truncated
    assert back == events[:-1]


def test_corrupted_record_stops_reading(tmp_path, events):
    path = write(tmp_path / "a.clmu", events[:100])
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0xFF
    path.write_bytes(bytes(data))
    info, back = read_all(path)
    assert info.truncated
    assert 0 < len(back) < 100
    assert back == events[: len(back)]


def test_rejects_foreign_and_future_files(tmp_path):
    (tmp_path / "x.clmu").write_bytes(b"NOPE\x01\x00")
    with pytest.raises(RecordingError):
        RecordingReader(tmp_path / "x.clmu")
    (tmp_path / "y.clmu").write_bytes(b"CLMU\x63\x00")
    with pytest.raises(RecordingError, match="version"):
        RecordingReader(tmp_path / "y.clmu")


def test_status_events_roundtrip(tmp_path):
    ev = [SourceStatus(SourceState.STALE, "è fermo", 5)]
    _, back = read_all(write(tmp_path / "s.clmu", ev))
    assert back == ev
