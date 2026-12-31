"""Balance of the tyre temperatures and the measured effect of a setup change (ADR-0037)."""

from types import SimpleNamespace

import pytest
from test_setup_wide import REAL

from coach_lmu.coaching import setup_advice as A
from coach_lmu.config import load_config
from coach_lmu.core import heat
from coach_lmu.core.setup import Facts
from coach_lmu.setup_history import add_heat
from coach_lmu.storage.db import Database

CFG = load_config()["setup"]


def _shift(stint, *by):
    return tuple(tuple(t + d for t, d in zip(lap, by)) for lap in stint)


def test_the_real_stint_is_balanced_front_to_rear_and_hot_on_the_left():
    b = heat.balance(REAL, CFG)
    assert (round(b.front), round(b.rear), round(b.left_front), round(b.left_rear), b.wheel) == (83, 79, 12, 8, 0)
    text = A.balance_text(b, CFG["heat_axle_c"])
    assert "abbastanza vicine" in text and "Davanti la sinistra ha 12 °C in più" in text and "Stima: l'anteriore sinistra" in text
    assert heat.balance(REAL[:4], CFG) is None


def test_the_estimate_of_the_settled_temperature():
    known = [30.0] + [95.0 - 45.0 * 2.718281828 ** (-n / 3.7) for n in range(12)]
    assert heat.settles(known, CFG) == pytest.approx(95.0, abs=0.5)
    fl = [lap[0] for lap in REAL]
    assert 90 < heat.settles(fl, CFG) < 98
    assert heat.settles(fl[:8], CFG) is None                                     # too few laps
    assert heat.settles([30.0 + 3 * n for n in range(12)], CFG) is None          # straight up: no end in sight
    assert heat.settles([30, 80, 60, 85, 50, 90, 55, 88, 52, 86], CFG) is None   # no curve in it


def test_a_change_is_measured_lap_by_lap_of_the_stint():
    got = heat.change(REAL, _shift(REAL, -3, -3, 0, 0), CFG)
    assert got == pytest.approx((-3, -3, 0, 0))
    assert A.heat_text(got, CFG["heat_noise_c"]) == "Gomme: davanti 3 °C in meno, dietro quasi uguali."
    assert heat.change(REAL, _shift(REAL[:7], 4, 4, 4, 4), CFG) == pytest.approx((4,) * 4)
    assert heat.change(REAL, REAL[:4], CFG) is None and heat.change((), REAL, CFG) is None
    assert heat.change(REAL, _shift(REAL, 9, 9, 9, 9), CFG) is None              # started from other temperatures


def test_heat_of_trials_leaves_out_another_track():
    tr = lambda kind: SimpleNamespace(verdict=SimpleNamespace(kind=kind), before_session=1, after_sessions=[2, 3], heat=None)
    ok, other = tr("unclear"), tr("track")
    add_heat([other, ok], {1: REAL, 2: REAL[:3], 3: _shift(REAL, 3, 3, 3, 3)}.get, CFG)
    assert ok.heat == pytest.approx((3,) * 4) and other.heat is None


def test_what_is_said_about_front_and_rear():
    def says(front, rear, b):
        stint = _shift(REAL, front, front, rear, rear)
        return A.judgement(b, "", True, [], Facts(carcass=stint, balance=heat.balance(stint, CFG)), 0.1, (70.0, 90.0), 8.0)
    assert says(0, 0, "front_hotter")[1] is False and says(10, 0, "front_hotter")[1] is True
    text, ok = says(0, 15, "front_hotter")
    assert not ok and "contrario" in text and says(0, 15, "rear_hotter")[1] is True


def test_the_stint_is_kept_in_the_archive(tmp_path):
    db = Database(tmp_path / "c.db")
    with db.conn:
        db.conn.execute("INSERT INTO sessions (recording_path, source, track_name, track_length, vehicle_name, vehicle_class, session_type) "
                        "VALUES ('x','lmu','T',1,'V','GT3',1)")
    assert db.heat(1) is None
    db.save_heat(1, REAL)
    assert db.heat(1) == REAL
    db.save_heat(1, ())
    assert db.heat(1) == ()


def test_the_class_comes_from_the_setup_files_when_the_game_leaves_it_empty(tmp_path, monkeypatch):
    from test_gui import _record
    from test_setup import svm

    from coach_lmu.cli import main
    from coach_lmu.config import load_config as full
    from coach_lmu.storage.paths import data_dir
    from coach_lmu.ui.setup_page import load_view
    monkeypatch.setenv("COACH_LMU_DATA_DIR", str(tmp_path / "data"))
    folder = tmp_path / "game" / "Synthetic Ring"
    folder.mkdir(parents=True)
    (folder / "a.svm").write_bytes(svm(car="LMP2 Synthetic_GT3").encode("cp1252"))
    monkeypatch.setenv("COACH_LMU_SETUPS_DIR", str(tmp_path / "game"))
    _record(1, laps="4")
    assert main(["analyze", "1"]) == 0
    db = Database(next(data_dir().glob("*.db")))
    with db.conn:
        db.conn.execute("UPDATE sessions SET vehicle_class = ''")
    v = load_view(db, full())
    assert v.files and "LMP2" in v.car_class and v.window == (75, 90)
