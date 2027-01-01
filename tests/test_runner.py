import queue
import time

import numpy as np

from coach_lmu.sources.base import SourceState, SourceStatus, TelemetrySample
from coach_lmu.sources.runner import AcquisitionThread
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource


def drain(q):
    out = []
    while True:
        try:
            out.append(q.get_nowait())
        except queue.Empty:
            return out


def test_lossless_queue_receives_everything_in_order():
    src = SyntheticSource(SyntheticScenario(laps=("flying",)))
    q = queue.Queue()
    acq = AcquisitionThread(src, [q])
    acq.start(); acq.join(30)
    got = drain(q)
    assert not acq.is_alive() and acq.error is None
    assert got[-1].state == SourceState.ENDED
    tel = [e.elapsed_time for e in got if isinstance(e, TelemetrySample)]
    assert tel == [e.elapsed_time for e in src.events if isinstance(e, TelemetrySample)]
    assert acq.dropped == [0]


def test_full_lossy_queue_never_blocks_and_keeps_terminal_status():
    src = SyntheticSource(SyntheticScenario(laps=("flying",)))
    small = queue.Queue(maxsize=10)
    full = queue.Queue()
    acq = AcquisitionThread(src, [small, full])
    acq.start(); acq.join(30)
    assert not acq.is_alive()
    assert acq.dropped[0] > 0 and acq.dropped[1] == 0
    last = drain(small)[-1]
    assert isinstance(last, SourceStatus) and last.state == SourceState.ENDED


def test_source_exception_is_reported_not_swallowed():
    class Boom(SyntheticSource):
        def read(self):
            raise OSError("buffer vanished")
    q = queue.Queue()
    acq = AcquisitionThread(Boom(SyntheticScenario(laps=("flying",))), [q], give_up_s=0.3)
    acq.start(); acq.join(30)
    assert isinstance(acq.error, OSError)
    assert drain(q)[-1].state == SourceState.ERROR


def test_realtime_100hz_delivery_latency():
    """Foundation for the brake beep: samples paced at 100 Hz in real time reach
    the consumer well under the 50 ms budget (read -> consumer)."""
    src = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=3.0), speed=1.0)
    q = queue.Queue(maxsize=1000)
    acq = AcquisitionThread(src, [q], poll_interval_s=0.001)
    latencies, stamps = [], []
    acq.start()
    while True:
        e = q.get(timeout=10)
        if isinstance(e, TelemetrySample):
            latencies.append((time.perf_counter_ns() - e.host_ns) / 1e6)
            stamps.append(time.perf_counter())
        if isinstance(e, SourceStatus) and e.state == SourceState.ENDED:
            break
    acq.join(5)
    assert len(latencies) >= 300
    assert np.percentile(latencies, 99) < 50.0
    rate = (len(stamps) - 1) / (stamps[-1] - stamps[0])
    assert 90 <= rate <= 110
