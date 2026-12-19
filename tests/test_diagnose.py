import io

from coach_lmu.diagnose import run_diagnose, sanitize_dump
from coach_lmu.sources import lmu_layout as L
from coach_lmu.sources.base import ScoringSample, SessionInfo, TelemetrySample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.sources.win32_shm import MappingNotFound
from lmu_fake import FakeLmu


class Sim:
    """Fake clock + game: each sleep advances 10 ms and writes the next synthetic frame."""
    def __init__(self):
        self.t = 0.0
        self.fake = FakeLmu()
        syn = SyntheticSource(SyntheticScenario(laps=("flying",), abrupt_end_after_s=8.0))
        self.fake.write_session(next(e for e in syn.events if isinstance(e, SessionInfo)))
        self.events = iter(syn.events)

    def clock(self):
        return self.t

    def sleep(self, dt):
        self.t += 0.01
        for ev in self.events:
            if isinstance(ev, TelemetrySample):
                self.fake.write_telemetry(ev)
                break
            if isinstance(ev, ScoringSample):
                self.fake.write_scoring(ev)


def test_diagnose_on_emulated_game(tmp_path):
    sim = Sim()
    buf = io.StringIO()
    dump = tmp_path / "dump.bin"
    res = run_diagnose(lambda: sim.fake.view(), None, seconds=5.0, out=buf,
                       monotonic=sim.clock, sleep=sim.sleep, dump_path=dump)
    text = buf.getvalue()
    assert res.ok, text
    assert "campioni nuovi · 100.0 Hz (orologio PC) · 100.0 Hz (orologio gioco)" in text
    assert "scoring:    25 aggiornamenti · 5.0 Hz" in text
    assert "Synthetic Ring" in text and "Synthetic GT3 #397" in text
    assert "spostamento/velocità (deve essere ≈ 1.00): 1.00" in text
    assert "asse longitudinale di mLocalVel: z, segno andando avanti: +" in text
    assert text.count("\n  ") > 10
    assert dump.stat().st_size == L.LAYOUT_SIZE


def test_diagnose_without_game_explains_what_to_do():
    buf = io.StringIO()
    def absent():
        raise MappingNotFound(2, "not found")
    res = run_diagnose(absent, None, seconds=1, out=buf)
    assert not res.ok and "Enable Plugins" in buf.getvalue()


def test_diagnose_game_closed_but_buffer_held_open():
    """State observed on the user's PC: LMU closed, TinyPedal keeping LMU_Data alive."""
    fake = FakeLmu(game_version=15000)
    fake.obj.telemetry.playerHasVehicle = False
    fake.set_events("SME_UNINIT_APPLICATION")
    t = [0.0]
    def sleep(dt):
        t[0] += 0.01
    buf = io.StringIO()
    res = run_diagnose(lambda: fake.view(), None, seconds=1.0, out=buf, monotonic=lambda: t[0], sleep=sleep)
    text = buf.getvalue()
    assert not res.ok
    assert "il gioco si è chiuso" in text and "TinyPedal" in text
    assert "coda eventi = ['SME_UNINIT_APPLICATION']" in text


def test_sanitized_dump_has_no_personal_data():
    fake = FakeLmu()
    si = fake.obj.scoring.scoringInfo
    si.mPlayerName = b"Mario Rossi"
    si.mServerName = b"My Server"
    si.mServerPublicIP = 123456
    fake.obj.paths.userData = b"C:\\Users\\mario\\LMU"
    fake.obj.scoring.vehScoringInfo[2].mDriverName = b"Mario Rossi"
    fake.obj.scoring.vehScoringInfo[2].mSteamID = 7656119
    fake.obj.scoring.scoringStream = b"<Driver>Mario Rossi</Driver>"
    fake.player_telem.mElapsedTime = 12.5
    out = sanitize_dump(bytes(fake.buf))
    assert b"Mario" not in out and b"mario" not in out and b"My Server" not in out
    clean = L.SharedMemoryObjectOut.from_buffer_copy(out)
    assert clean.scoring.vehScoringInfo[2].mSteamID == 0 and clean.scoring.scoringInfo.mServerPublicIP == 0
    assert clean.telemetry.telemInfo[1].mElapsedTime == 12.5      # telemetry untouched
