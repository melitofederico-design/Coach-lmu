"""The tyres on the car and their optimal temperature, from what LMU publishes (ADR-0038)."""

from collections import Counter

import pytest
from test_regressions import record
from test_setup import CFG
from test_setup_wide import REAL

from coach_lmu import refresh as R
from coach_lmu.cli import _analyze_session
from coach_lmu.coaching import setup_advice as A
from coach_lmu.core.fitted import corrected, elected, observe
from coach_lmu.core.setup import Facts, car_data
from coach_lmu.sources.base import CAR_FIELDS, WHEEL_FIELDS, CarState, Compound, TelemetrySample
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
from coach_lmu.storage import paths
from coach_lmu.storage.db import Database

BEST = (92.0,) * 4


def _drive(name, optimal, seed=1, laps=8):
    """``optimal``: the value published at a time since the start."""
    out, t0 = [], None
    for i, e in enumerate(SyntheticSource(SyntheticScenario(laps=("out", *["flying"] * laps), seed=seed, compound=name)).events):
        out.append(e)
        if isinstance(e, TelemetrySample) and i % 10 == 0:
            t0 = e.elapsed_time if t0 is None else t0
            wheel = dict.fromkeys(WHEEL_FIELDS, 0.0) | {"carcass": 350.0, "optimal": optimal(e.elapsed_time - t0)}
            out.append(CarState(e.elapsed_time, (0.0,) * len(CAR_FIELDS), tuple(wheel.values()) * 4))
    return out


def test_names_are_learned_only_from_recordings_that_agree_with_themselves():
    votes = Counter()
    observe(_drive("Medium", lambda t: 92.0), votes)
    observe(_drive("Wet", lambda t: 50.0), votes)
    observe(_drive("Wet", lambda t: 50.0 if t < 10 else 92.0), votes)          # the default name, then other tyres
    known = elected(votes)
    assert sorted((n, v) for (_, n), v in known.items()) == [("Medium", 92), ("Wet", 50)]


def test_a_wrong_name_is_corrected_and_nothing_is_guessed():
    votes = Counter()
    observe(_drive("Medium", lambda t: 92.0), votes)
    wrong = _drive("Wet", lambda t: 50.0 if t < 10 else 92.0)
    added = lambda ev, known: [e.front for e in corrected(ev, known) if isinstance(e, Compound)]
    assert added(wrong, elected(votes)) == []                                  # what a Wet looks like is not known yet
    observe(_drive("Wet", lambda t: 50.0), votes)
    known = elected(votes)
    assert added(wrong, known) == ["Medium"]
    assert added(_drive("Medium", lambda t: 92.0), known) == [] and added(_drive("Hard", lambda t: 92.0), known) == []
    assert added(_drive("Wet", lambda t: 0.0), known) == []                    # not published


def test_the_archive_moves_the_laps_to_the_right_tyres(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_LMU_DATA_DIR", str(tmp_path))
    for i, (name, best) in enumerate((("Wet", lambda t: 50.0 if t < 10 else 92.0), ("Medium", lambda t: 92.0), ("Wet", lambda t: 50.0))):
        assert _analyze_session(str(record(f"s{i}", _drive(name, best, i + 1), 1_700_000_000 + i * 9000)))
    db = Database(paths.database_path())
    names = lambda i: {r[0].rpartition("|")[2] for r in db.conn.execute("SELECT key_id FROM lap_traces WHERE session_id = ?", (i,))}
    assert [names(i) for i in (1, 2, 3)] == [{"Wet"}, {"Medium"}, {"Wet"}]
    old = db.conn.execute("SELECT key_id FROM lap_traces WHERE session_id = 1").fetchone()[0]
    laps = db.valid_laps(1)
    db.save_setup(1, old, "a", "{}", 1.0)
    with db.conn:
        db.conn.execute("UPDATE sessions SET rules = 1")
    res = R.refresh()
    assert res.sessions == 3 and not res.failed and res.removed == 0 and res.backup.exists()
    assert [names(i) for i in (1, 2, 3)] == [{"Medium"}, {"Medium"}, {"Wet"}] and db.valid_laps(1) == laps
    assert [r["session_id"] for r in db.setups_used(old.replace("|Wet", "|Medium"))] == [1] and not db.setups_used(old)
    assert db.session(1)["compound"] == "Medium"
    _analyze_session("1")                                                      # opened again later: still right
    assert names(1) == {"Medium"}
    db.close()


def test_the_optimal_temperature_is_read_in_celsius():
    assert car_data(_drive("Medium", lambda t: 92.0), CFG)[1].optimal == BEST
    assert car_data(_drive("Medium", lambda t: 365.15), CFG)[1].optimal is None


def test_what_is_said_against_the_optimal_temperature():
    text = A.optimal_text("", REAL, BEST, 10.0)
    assert "secondo LMU: 92 °C" in text and "l'anteriore sinistra: carcassa a 89 °C, 3 °C sotto l'ottimale" in text
    assert "la più fredda era la posteriore destra" in text and "17 °C sotto" in text
    wet = A.optimal_text("hot", REAL[:5], (50.0,) * 4, 10.0)
    assert "24 °C sopra l'ottimale" in wet and "più fredda" not in wet
    assert "in linea" in A.optimal_text("hot", ((91.0,) * 4,), BEST, 10.0)
    assert "nessuna era più di 10 °C sotto" in A.optimal_text("cold", ((85.0,) * 4,), BEST, 10.0)
    assert "80 davanti e 90 dietro" in A.optimal_text("hot", REAL, (80.0, 80.0, 90.0, 90.0), 10.0)
    said = A.judgement("cold", "", True, [], Facts(carcass=REAL, optimal=BEST), 0.1, (70.0, 90.0))[0]
    assert "secondo LMU" in said and "indicativa" not in said
    assert "secondo LMU" not in A.judgement("cold", "", True, [], Facts(carcass=REAL), 0.1, (70.0, 90.0))[0]
