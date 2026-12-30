"""Setup trials (ADR-0017): one change at a time, judged by the lap times."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from coach_lmu.coaching import setup_advice as A
from coach_lmu.config import load_defaults
from coach_lmu.core.carsetup import NAMES, CarSetup, differences, parse, same_car, same_track, uneven
from coach_lmu.core.reference import RefKey
from coach_lmu.core.setup import tyres, verdict
from coach_lmu.setup_history import best_lap, guess, keep_files, trials
from coach_lmu.sources.base import CAR_FIELDS, WHEEL_FIELDS, CarState, TelemetrySample
from coach_lmu.sources.lmu_setups import SavedSetup, saved_setups
from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource

CFG = load_defaults()["setup"]


class Lap:
    def __init__(self, t, fuel=None, track=None):
        self.lap_time, self.meta = t, {"fuel": fuel, "track": track}


def on(grip=3, temp=36.0, wet=0.0, rain=0.0):
    return {"grip": grip, "temp": temp, "air": 20.0, "wet": wet, "rain": rain}


def laps(*times, fuel=None, track=on()):
    return [Lap(t, fuel, track) for t in times]


def test_verdict():
    base = laps(100.0, 100.1, 99.9, 100.0)
    assert verdict(base, laps(99.4, 99.5, 99.3), CFG).kind == "better"
    assert verdict(base, laps(100.6, 100.5, 100.7), CFG).kind == "worse"
    assert verdict(base, laps(99.9, 100.0, 100.1), CFG).kind == "unclear"
    assert verdict(base, laps(99.0, 101.0, 99.4), CFG).kind == "unclear"           # faster, but within the spread
    assert verdict(base, laps(99.0, 99.0), CFG).kind == "waiting"
    v = verdict(laps(100.0, 100.1, 99.9, fuel=0.8), laps(99.0, 99.1, 98.9, fuel=0.3), CFG)
    assert v.kind == "fuel" and "Non confrontabile" in A.verdict_text(v)
    assert A.verdict_text(verdict(base, laps(99.4, 99.5, 99.3), CFG)) == "Giro tipico 0,60 s più veloce. Tienila."


def _with_states(events, temp_k=363.15, pressure=170.0):
    out, t0 = [], None
    for i, e in enumerate(events):
        out.append(e)
        if isinstance(e, TelemetrySample) and i % 10 == 0:
            t0 = e.elapsed_time if t0 is None else t0
            wheels = []
            for w in range(4):
                v = dict.fromkeys(WHEEL_FIELDS, 0.0)
                v.update(surface_left=temp_k - 5, surface_center=temp_k, surface_right=temp_k + 5, pressure=pressure,
                         wear=1.0 - 1e-4 * (e.elapsed_time - t0))
                wheels += v.values()
            out.append(CarState(e.elapsed_time, (0.0,) * len(CAR_FIELDS), tuple(wheels)))
    return out


def test_tyres_inside_outside_and_plausibility():
    ev = SyntheticSource(SyntheticScenario()).events
    fl, fr, *_ = tyres(_with_states(ev), CFG)
    assert (fl.inside, fl.middle, fl.outside) == pytest.approx((95.0, 90.0, 85.0))
    assert (fr.inside, fr.outside) == pytest.approx((85.0, 95.0))
    assert fl.pressure == 170.0 and fl.wear_per_lap == pytest.approx(0.0065, rel=0.05)
    odd = tyres(_with_states(ev, temp_k=90.0, pressure=2.0), CFG)[0]             # not kelvin, not kPa: not shown
    assert odd.middle is None and odd.pressure is None
    assert tyres(ev, CFG) == []


SVM = """VehicleClassSetting="{car} WEC2026"
UpgradeSetting=(1,0,0,0)
[GENERAL]
FuelSetting={fuel}//x
[REARWING]
RWSetting=0//P1
[SUSPENSION]
FrontAntiSwaySetting=18//30x3 6-6 (dura)
RearAntiSwaySetting=0//Separata
RearToeInSetting=18//0.12 °
[CONTROLS]
RearBrakeSetting={bias}//b{bias}
TractionControlMapSetting=6//6
TCPowerCutMapSetting=7//7
TCSlipAngleMapSetting=5//Linked
AntilockBrakeSystemMapSetting=0//N/A
[DRIVELINE]
DiffPreloadSetting=0//Non-adjustable
[FRONTLEFT]
SpringSetting={spring}//s{spring}
FastBumpSetting=3//4
[FRONTRIGHT]
SpringSetting={spring}//s{spring}
FastBumpSetting=1//2
"""


def svm(car="Ford_Mustang_LMGT3 GT3", bias=22, spring=9, fuel=50):
    return SVM.format(car=car, bias=bias, spring=spring, fuel=fuel)


def test_parse_diff_and_sides():
    a, b = parse(svm()), parse(svm(bias=17, fuel=10))
    d = differences(b, a)
    assert [(x.field, x.step, x.as_text()) for x in d] == [
        ("CONTROLS.RearBrake", 1, "Ripartizione di frenata: b17 → b22")]                # fuel is not a setup change
    assert differences(a, parse(svm().replace("(dura)", "(hard)").replace("Separata", "Detached"))) == []
    assert uneven(a) == ["Ammortizzatori, compressione veloce davanti: 4 sx / 2 dx"]
    assert CarSetup.from_json(a.to_json()) == a
    assert parse("not a setup") is None


def test_what_can_move():
    s = parse(svm())
    can = lambda f: (s.can_move(f, -1), s.can_move(f, 1))
    assert can("SUSPENSION.FrontAntiSway") == (True, False)            # marked as the hardest
    assert can("SUSPENSION.RearAntiSway") == (False, True)             # detached
    assert can("REARWING.RW") == (False, True)
    for f in ("CONTROLS.AntilockBrakeSystemMap", "CONTROLS.TCSlipAngleMap", "DRIVELINE.DiffPreload", "REAR.Spring"):
        assert can(f) == (False, False)


def test_only_possible_changes_with_the_current_value():
    s = parse(svm())
    assert A.suggest(s, "under", "entry", set()).text == "Ripartizione di frenata: un passo verso il posteriore (ora b22)"
    assert "(da b22 a 51.2)" in A.suggest(s, "under", "entry", set(), {("CONTROLS.RearBrake", 23): "51.2"}).text
    for b, _ in A.BEHAVIOURS:
        for ph, _ in A.PHASES:
            tried = set()
            while (c := A.suggest(s, b, ph, tried)) is not None:
                assert s.can_move(*c.id) and c.field in NAMES
                tried.add(c.id)
    assert {f for (f, _) in A._MOVES} <= set(NAMES)
    assert {m for r in A._RULES.values() for m in r} <= set(A._MOVES)


def test_car_and_track_names():
    assert same_car("Ford Mustang LMGT3", "Ford_Mustang_LMGT3 GT3 WEC2026")
    assert same_car("Oreca 07", "LMP2 Oreca_07 WEC2026")
    assert not same_car("Oreca 07", "Ford_Mustang_LMGT3 GT3 WEC2026")
    assert same_track("Watkins Glen International", "Watkins Glen International")
    assert not same_track("Watkins Glen International", "Watkinsglen Short")


def test_saved_setups_are_read_from_the_game_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_LMU_SETUPS_DIR", str(tmp_path))
    (tmp_path / "Monza").mkdir()
    (tmp_path / "Monza" / "a.svm").write_bytes(svm().encode("cp1252"))
    (tmp_path / "Monza" / "b.svm").write_bytes(svm().encode("utf-8"))
    (tmp_path / "Monza" / "bad.svm").write_bytes(b"\x00\xff")
    found = saved_setups()
    assert {f.ref for f in found} == {"Monza/a", "Monza/b"}
    assert all(f.setup.values["SUSPENSION.RearToeIn"].label == "0.12 °" for f in found)
    monkeypatch.setenv("COACH_LMU_SETUPS_DIR", str(tmp_path / "none"))
    assert saved_setups() == []


def test_guess_of_the_setup_in_use():
    key = RefKey("Ford Mustang LMGT3", "Monza", 5793, "asciutto")
    f = lambda name, t, folder="Monza", car="Ford_Mustang_LMGT3 GT3": SavedSetup(folder, name, t, parse(svm(car=car)))
    files = [f("other car", 9, car="LMP2 Oreca_07"), f("other track", 8, "Spa"), f("new", 5), f("old", 1)]
    assert guess(key, files, []).name == "new"
    assert guess(key, files, [{"ref": "Monza/old", "taken_at": 6}]).name == "old"       # nothing saved since
    assert guess(key, files, [{"ref": "Monza/old", "taken_at": 4}]).name == "new"
    assert guess(key, files, [{"ref": "Monza/gone", "taken_at": 6}]) is None
    assert guess(key, files[:2], []) is None


def test_each_setup_against_the_most_similar_one():
    a, b, c = parse(svm()), parse(svm(bias=23)), parse(svm(spring=8))
    good, bad, best = laps(100.0, 100.1, 99.9), laps(101.0, 101.1, 100.9), laps(99.0, 99.1, 98.9)
    sessions = [(1, "", good), (2, "", bad), (3, "", best), (4, "", best)]
    one, two = trials(sessions, {1: a, 2: b, 3: c, 4: c}, CFG)
    assert [d.field for d in one.changes] == ["CONTROLS.RearBrake"] and one.verdict.kind == "worse"
    # b was undone: c is a + softer springs, so it is judged against a
    assert [d.field for d in two.changes] == ["FRONT.Spring"]
    assert two.verdict.change_s == pytest.approx(-1.0) and two.verdict.laps == 6
    assert len(trials(sessions, {1: a, 2: b, 3: a}, CFG)) == 1                          # going back is not a trial
    assert trials(sessions, {}, CFG) == []


def test_the_setup_of_the_best_lap():
    a, b = parse(svm()), parse(svm(bias=23))
    when = "2026-12-20 20:00:00"
    fast, slow = (1, when, laps(100.0, 99.0, 100.1)), (2, "2026-12-21 20:00:00", laps(101.0, 101.1, 100.9))
    best = best_lap([fast, slow], {1: a, 2: b}, {1: "Monza/a", 2: "Monza/b"}, CFG)
    assert (best.session_id, best.lap_time, best.ref, best.setup, best.is_last) == (1, 99.0, "Monza/a", a, False)
    assert [d.as_text() for d in best.since.changes] == ["Ripartizione di frenata: b22 → b23"]
    assert best.since.verdict.kind == "worse" and "ripartire dall'assetto del giro migliore" in A.best_text(best, CFG)
    assert "stesso assetto" in A.best_text(best_lap([fast, slow], {1: a, 2: a}, {}, CFG), CFG)
    assert best_lap([fast], {1: a}, {}, CFG).is_last and best_lap([], {}, {}, CFG) is None
    unknown = best_lap([fast, slow], {2: b}, {2: "Monza/b"}, CFG)
    assert unknown.setup is None and unknown.since is None and "senza l'assetto" in A.best_text(unknown, CFG)
    assert "qui sotto" in A.best_text(unknown, CFG) and "qui sopra" in A.best_text(best_lap([fast], {}, {}, CFG), CFG)
    at = datetime(2026, 12, 20, 20, tzinfo=timezone.utc).timestamp()
    assert unknown.saved_later(SavedSetup("Monza", "a", at + 1, a)) and not unknown.saved_later(SavedSetup("Monza", "a", at - 1, a))


def test_a_lucky_lap_does_not_make_a_better_setup():
    a, b = parse(svm()), parse(svm(bias=23))
    best = best_lap([(1, "2026-12-20 20:00:00", laps(98.0, 101.0, 101.1, 101.0, 101.1, 101.0, 101.1)),
                     (2, "2026-12-21 20:00:00", laps(99.0, 99.1, 99.0, 99.1))], {1: a, 2: b}, {}, CFG)
    assert best.lap_time == 98.0 and best.since.verdict.kind == "better" and "tieni l'assetto di adesso" in A.best_text(best, CFG)


def test_another_track_is_not_a_better_setup():
    base, slow = laps(100.0, 100.1, 99.9), (101.0, 101.1, 100.9)
    for other, words in ((on(grip=1), "grip da alto a basso"), (on(temp=45.0), "asfalto da 36 °C a 45 °C"),
                         (on(wet=0.125), "acqua in pista da 0% a 12%"), (on(rain=0.2), "pioggia da 0% a 20%")):
        v = verdict(base, laps(*slow, track=other), CFG)
        assert v.kind == "track" and words in A.verdict_text(v, CFG) and "Non confrontabile" in A.verdict_text(v, CFG)
    assert verdict(base, laps(*slow, track=on(temp=39.0)), CFG).kind == "worse"           # a normal drift


def test_only_the_laps_on_a_similar_track_count():
    before = laps(100.0, 100.1, 99.9) + laps(110.0, 110.1, 109.9, track=on(wet=0.3))      # it started raining
    v = verdict(before, laps(99.0, 99.1, 98.9), CFG)
    assert v.kind == "better" and v.change_s == pytest.approx(-1.0) and not v.unsure
    old = {"grip": None, "temp": 36.0, "air": 20.0, "wet": 0.0, "rain": 0.0}
    v = verdict(laps(100.0, 100.1, 99.9, track=old), laps(99.0, 99.1, 98.9), CFG)
    assert v.kind == "better" and v.unsure and "grip non è registrato" in A.verdict_text(v, CFG)


def test_a_trial_uses_the_base_session_with_the_same_track():
    a, b = parse(svm()), parse(svm(bias=23))
    sessions = [(1, "", laps(100.0, 100.1, 99.9)), (2, "", laps(97.0, 97.1, 96.9, track=on(grip=4))), (3, "", laps(99.0, 99.1, 98.9))]
    (t,) = trials(sessions, {1: a, 2: a, 3: b}, CFG)
    assert t.verdict.kind == "better" and t.verdict.change_s == pytest.approx(-1.0)       # against session 1, not 2


def test_the_best_lap_on_another_track_says_so():
    a, b = parse(svm()), parse(svm(bias=23))
    best = best_lap([(1, "2026-12-20 20:00:00", laps(99.0, 99.1, 98.9, track=on(grip=4))),
                     (2, "2026-12-21 20:00:00", laps(101.0, 101.1, 100.9))], {1: a, 2: b}, {}, CFG)
    text = A.best_text(best, CFG)
    assert best.track_changed and "grip da saturo a alto" in text and "non si possono confrontare" in text
    assert "ripartire" not in text
    assert A.track_text(on()) == "grip alto, asfalto 36 °C, aria 20 °C, pista asciutta"
    assert A.track_text({}) == "condizioni non registrate"


def test_the_file_is_kept_while_it_still_has_the_same_values(tmp_path):
    from coach_lmu.storage.db import Database
    db = Database(tmp_path / "x.db")
    db.conn.execute("PRAGMA foreign_keys = OFF")
    a, b = parse(svm()), parse(svm(bias=23))
    for sid, ref in ((1, "Monza/same"), (2, "Monza/changed"), (3, "Monza/gone")):
        db.save_setup(sid, "k", ref, a.to_json(), 0.0)
    keep_files(db, "k", [SavedSetup("Monza", "same", 1, a, b"file"), SavedSetup("Monza", "changed", 1, b, b"other")])
    assert [r["raw"] for r in db.setups_used("k")] == [b"file", None, None]
    keep_files(db, "k", [SavedSetup("Monza", "same", 1, a, b"newer")])
    assert db.setups_used("k")[0]["raw"] == b"file"                    # a kept file is never replaced
    db.close()
