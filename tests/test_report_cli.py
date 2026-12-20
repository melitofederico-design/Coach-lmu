"""Phase 3: analysis storage, CLI analyze/report/corners, HTML report determinism."""

from __future__ import annotations

import re

import numpy as np
import pytest

from coach_lmu.cli import main
from coach_lmu.config import load_defaults
from coach_lmu.core.analysis import analyze
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage import paths
from coach_lmu.storage.db import Database, blob_to_trace, trace_to_blob
from coach_lmu.storage.recording import RecordingWriter, read_all
from coach_lmu.ui.report import render

CFG = load_defaults()


def _record(path, laps=("out", "flying", "flying", "flying", "flying", "in"), seed=397):
    src = SyntheticSource(SyntheticScenario(laps=laps, seed=seed))
    with RecordingWriter(path, {"source": "synthetic"}) as w:
        for ev in src.iter_all():
            w.write(ev)
    return src


@pytest.fixture
def recording(tmp_path):
    path = tmp_path / "s1.clmu"
    _record(path)
    return path


def test_trace_blob_round_trip():
    ka = analyze(SyntheticSource(SyntheticScenario()).events, CFG).keys[0]
    tr = ka.reference
    back = blob_to_trace(trace_to_blob(tr), tr.lap_time, tr.label, {})
    np.testing.assert_array_equal(back.t, tr.t)
    np.testing.assert_allclose(back.speed, tr.speed, rtol=1e-6)
    np.testing.assert_allclose(back.x, tr.x, atol=1e-3)


def test_analyze_cli_registers_and_prints(recording, capsys):
    assert main(["analyze", str(recording)]) == 0
    out = capsys.readouterr().out
    assert "Sessione #1" in out and "[riferimento]" in out and "le curve dove perdi più tempo" in out
    assert "out lap" in out and "in lap" in out
    db = Database(paths.database_path())
    assert len(db.sessions()) == 1
    assert len(db.prior_traces(next(iter(db.trace_keys(99))), 99)) == 4   # 4 valid laps saved
    assert len(db.corner_map("Synthetic Ring|3842")) == 6
    db.close()
    # analysing again (by id) does not register a second session
    assert main(["analyze", "1"]) == 0
    db = Database(paths.database_path())
    assert len(db.sessions()) == 1
    db.close()


def test_report_lists_every_corner_and_is_self_contained(recording, tmp_path, capsys):
    out = tmp_path / "r.html"
    assert main(["report", str(recording), "--out", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    for n in range(1, 7):
        assert f"Curva {n}" in page
    assert "le 3 curve dove perdi più tempo" in page and "stima" in page and "Esercizio:" in page
    for header in ("Staccata (m)", "Pressione max", "Dist. frenata (m)", "Durata (s)", "Trail braking (m)",
                   "Inserimento (m)", "Vmin (km/h)", "Apice (m)", "Marcia min", "Gas &gt;10% (m)",
                   "Gas pieno (m)", "V uscita (km/h)", "Perdita media vs rif.", "vs ideale", "σ staccata (m)"):
        assert header in page, header
    # no external resources: nothing to fetch from the network
    assert not re.search(r'(src|href)\s*=\s*"https?:', page)
    assert "<script" not in page


def test_report_is_deterministic(recording, tmp_path):
    a, b = tmp_path / "a.html", tmp_path / "b.html"
    assert main(["report", str(recording), "--out", str(a)]) == 0
    assert main(["report", str(recording), "--out", str(b)]) == 0
    assert a.read_bytes() == b.read_bytes()


def test_replay_and_direct_source_give_the_same_report(recording):
    src = SyntheticSource(SyntheticScenario())
    direct = render(analyze(src.events, CFG), CFG, "t")
    _, events = read_all(recording)
    replayed = render(analyze(events, CFG), CFG, "t")
    assert direct == replayed


def test_second_session_uses_laps_of_the_first(tmp_path, capsys):
    _record(tmp_path / "s1.clmu")
    _record(tmp_path / "s2.clmu", seed=5)
    assert main(["analyze", str(tmp_path / "s1.clmu")]) == 0
    assert main(["analyze", str(tmp_path / "s2.clmu")]) == 0
    out = capsys.readouterr().out.split("Sessione #2")[1]
    assert "Riferimento" in out
    db = Database(paths.database_path())
    key = db.trace_keys(99)[0]
    assert len(db.prior_traces(key, 2)) == 4          # only session 1 is "prior" for session 2
    assert len(db.prior_traces(key, 3)) == 8
    db.close()


def test_rename_corner(recording, tmp_path, capsys):
    assert main(["analyze", str(recording)]) == 0
    assert main(["corners", "rename", "1", "3", "Variante del Bosco"]) == 0
    assert main(["corners", "list"]) == 0
    assert "Variante del Bosco" in capsys.readouterr().out
    out = tmp_path / "r.html"
    assert main(["report", "1", "--out", str(out)]) == 0
    assert "Variante del Bosco" in out.read_text(encoding="utf-8")
    assert main(["corners", "rename", "1", "42", "Nessuna"]) == 1


def test_report_with_too_few_laps_says_so(tmp_path):
    path = tmp_path / "short.clmu"
    _record(path, laps=("out", "flying", "flying", "in"))
    out = tmp_path / "r.html"
    assert main(["report", str(path), "--out", str(out)]) == 0
    page = out.read_text(encoding="utf-8")
    assert "Servono almeno 3 giri validi" in page


def test_report_without_valid_laps(tmp_path):
    path = tmp_path / "out.clmu"
    _record(path, laps=("out", "in"))
    out = tmp_path / "r.html"
    assert main(["report", str(path), "--out", str(out)]) == 0
    assert "Nessun giro valido completo" in out.read_text(encoding="utf-8")


def test_unknown_session(capsys):
    assert main(["analyze", "7"]) == 1
    assert main(["report", "missing.clmu"]) == 1
