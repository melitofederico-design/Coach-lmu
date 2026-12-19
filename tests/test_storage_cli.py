import sys
from pathlib import Path

import pytest

from coach_lmu.cli import main
from coach_lmu.core.session_summary import summarize
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage import paths
from coach_lmu.storage.db import MIGRATIONS, Database


def test_data_dir_override(tmp_path):
    assert paths.data_dir() == tmp_path / "data"
    assert paths.database_path().parent == paths.data_dir()


def test_db_schema_and_session_roundtrip(tmp_path):
    db = Database(tmp_path / "c.db")
    assert db.schema_version == len(MIGRATIONS)
    src = SyntheticSource(SyntheticScenario(laps=("flying", "invalid", "flying")))
    summary = summarize(src.events)
    sid = db.add_session(Path("x.clmu"), summary)
    laps = db.laps(sid)
    # a lap is seen as completed on the next scoring update; the last lap ends
    # together with the stream, so only the first two are recorded
    assert [lap["invalidated"] for lap in laps] == [0, 1]
    assert laps[0]["lap_time"] == pytest.approx(src.truth[0].lap_time)
    assert db.session(sid)["track_name"] == src.track.name
    db.close()
    db = Database(tmp_path / "c.db")            # reopening does not re-migrate
    assert len(db.sessions()) == 1


def test_summary_counts_rates_and_laps(default_source):
    s = summarize(default_source.events)
    assert s.telemetry_hz == pytest.approx(100.0, rel=1e-3)
    assert s.scoring_hz == pytest.approx(5.0, rel=1e-3)
    assert len(s.laps) == 5                    # the in lap ends with the stream
    assert s.laps[1].sector3 > 0


def test_cli_record_replay_sessions(tmp_path, capsys):
    out = tmp_path / "s.clmu"
    assert main(["record", "--source", "synthetic", "--laps", "1", "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "eventi persi: 0" in text and "giro  2" in text
    assert main(["replay", str(out)]) == 0
    assert "Synthetic Ring" in capsys.readouterr().out
    assert main(["sessions"]) == 0
    assert "#1" in capsys.readouterr().out


@pytest.mark.parametrize("cmd", [["analyze", "1"], ["report", "1"], ["live"]])
def test_later_phase_commands_say_so(cmd, capsys):
    assert main(cmd) == 2
    assert "Fase" in capsys.readouterr().err


@pytest.mark.skipif(sys.platform == "win32", reason="non-Windows behaviour")
@pytest.mark.parametrize("cmd", [["diagnose"], ["record", "--source", "lmu"]])
def test_live_commands_explain_windows_only(cmd, capsys):
    assert main(cmd) in (1, 2)
    assert "Windows" in capsys.readouterr().err


def test_replay_missing_file(tmp_path, capsys):
    assert main(["replay", str(tmp_path / "none.clmu")]) == 1
