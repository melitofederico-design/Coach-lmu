"""Slicks or wets, and the plan with rain (ADR-0032)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from coach_lmu.coaching import pitwall_it as W
from coach_lmu.coaching import strategy_it as T
from coach_lmu.config import load_defaults
from coach_lmu.core.pitwall import Call
from coach_lmu.core.rain import RainWatch, Tyres, WaterLap, compare
from coach_lmu.core.strategy import Race, plan, rain_plan

CFG = load_defaults()
RACE = Race(hours=8, lap_s=86.3, fuel_l=2.41, energy_pct=2.38, tank_l=103, stop_s=45, refuel_s=40, reserve_laps=0.2, drivers="A\nB\nC\nD",
            double=True)


def laps(water, medium=(), wet=()):
    return [WaterLap(water, s, "Medium") for s in medium] + [WaterLap(water, s, "Wet") for s in wet]


#: 10-20%: Medium faster by 2 s. 30-40%: Wet by 4 s. Nobody knows what happens in between.
KNOWN = compare(laps(0.15, (92, 92.2, 91.8), (94, 94.1, 93.9)) + laps(0.35, (103, 104, 102.5), (99, 99.2, 98.8)), CFG["rain"])


def test_only_the_same_water_is_compared_and_nothing_is_made_up():
    assert [round(b.gain, 1) for b in KNOWN.compared] == [-2.0, 4.0]
    assert KNOWN.gain(0.18) == pytest.approx(-2) and KNOWN.gain(0.39) == pytest.approx(4)
    assert KNOWN.gain(0.25) is None                                            # never driven
    assert KNOWN.gain(0.9) == pytest.approx(4) and KNOWN.gain(0.0) == pytest.approx(-2)
    assert compare(laps(0.35, (103, 104), (99, 99, 99)), CFG["rain"]).compared == []       # two laps are not enough
    assert compare(laps(0.02, (86,) * 5, (86,) * 5), CFG["rain"]).bands == []  # dry: the name of the tyres may be wrong


def call(lap=20, box=41, left=60, **kw):
    return Call(lap, left, 1, box, (30, 41), 0.5, False, None, 2.4, True, most=41, share=0.024, reserve=0.2, **kw)


def watch(water, compound, tyres=KNOWN):
    w = RainWatch(CFG["rain"], 45.0, 0.0)
    w.tyres, w.water, w.compound = tyres, water, compound
    return w


def test_a_stop_of_its_own_only_when_it_pays():
    w = watch(0.35, "Medium")
    assert w.apply(call(20)).fit is None                                       # one lap is not a trend
    c = w.apply(call(21))
    assert (c.fit.name, c.fit.now, c.box, c.tyres) == ("Wet", True, 21, True)  # 20 laps x 4 s against 65 s
    assert c.fill == pytest.approx(min(1.0, 41.2 * 0.024)) and c.stops_left == 2
    w = watch(0.35, "Medium")
    w.apply(call(29))
    c = w.apply(call(30))                                                      # 11 x 4 s is less than the stop
    assert not c.fit.now and c.box == 41 and W.work(c) == "benzina e gomme Wet"


def test_back_to_slicks_when_it_dries_and_silence_when_not_known():
    w = watch(0.12, "Wet")
    w.apply(call(35))
    assert w.apply(call(36)).fit.name == "Medium"
    for water, compound, tyres in ((0.25, "Medium", KNOWN), (0.35, "Wet", KNOWN), (0.35, "Medium", Tyres()), (0.35, "", KNOWN)):
        w = watch(water, compound, tyres)
        assert all(w.apply(call(k)).fit is None for k in range(20, 26))
    w = watch(0.35, "Medium")
    assert all(w.apply(call(k, box=None, left=70 - k)).fit is None for k in range(60, 66))      # too late to stop for it


def test_what_it_says():
    coach, w = W.WallCoach(CFG["pit_wall"]), watch(0.35, "Medium")
    said = [coach.on_call(w.apply(call(k)), 0) for k in range(20, 25)]
    assert said[1] == ["Rientra adesso e monta le Wet, sono più veloci di circa 4 secondi a giro."]
    assert [x for i, x in enumerate(said) if i != 1] == [[]] * 4               # said once
    coach, w = W.WallCoach(CFG["pit_wall"]), watch(0.35, "Medium")
    said = [x for k in range(29, 42) for x in coach.on_call(w.apply(call(k)), 0)]
    assert said[0].startswith("Alla prossima sosta monta le Wet") and said[1:] == [
        "Box tra 2 giri. Benzina e gomme Wet.", "Box alla fine di questo giro. Benzina e gomme Wet."]
    c = watch(0.35, "Medium").apply(call())
    assert "Acqua in pista: 35%" in W.panel(c)


def test_rain_in_the_last_two_stints():
    dry, r = plan(RACE), replace(RACE, rain_from=247.0)
    p = plan(r)
    assert p.laps < dry.laps and p.stops == 7
    assert [i for i, s in enumerate(p.stints) if s.wet] == [6] and p.stints[6].first == 247
    assert p.stints[6].end - p.stints[6].begin == pytest.approx(41 * 86.3 * 1.1)
    assert p.stints[5].end - p.stints[5].begin == pytest.approx(41 * 86.3)
    assert r.hours * 3600 <= p.time_s <= r.hours * 3600 + r.lap_s * 1.1 + 1
    assert "Coincide con la sosta 6 (giro 246)" in T.rain_text(r, rain_plan(r, p, 20.0))
    assert T.rows(r, p)[6][4].endswith("Wet se bagnato")


@pytest.mark.parametrize("hours", [1.5, 4, 6, 8])
def test_every_rain_adds_up(hours):
    for x in range(1, 340, 13):
        r = replace(RACE, hours=float(hours), rain_from=float(x), tyre_s=12.0)
        p = plan(r)
        assert sum(s.laps for s in p.stints) == p.laps and all(1 <= s.laps <= r.stint_laps for s in p.stints)
        assert p.time_s <= r.hours * 3600 + r.lap_s * 1.1 + 1
        assert T.rain_text(r, rain_plan(r, p, 20.0))
    assert plan(replace(RACE, rain_from=0.0)) == plan(RACE)


def test_rain_in_the_middle_of_a_stint_and_after_the_end():
    r = replace(RACE, rain_from=260.0)
    text = T.rain_text(r, rain_plan(r, plan(r), 20.0))
    assert "28 giri con le gomme da asciutto" in text and "65 s" in text and "2,3 s a giro" in text
    late = replace(RACE, rain_from=400.0)
    assert "oltre la fine" in T.rain_text(late, rain_plan(late, plan(late), 20.0))
    assert "Se prevedi pioggia" in T.rain_text(RACE, None)


def test_texts_of_the_comparison():
    text = T.tyres_text(KNOWN)
    assert "Acqua 10-20%: Medium più veloci di 2,0 s a giro (3 giri contro 3)." in text and "Acqua 30-40%: Wet più veloci di 4,0" in text
    assert "Non ho ancora giri sul bagnato" in T.tyres_text(None) and "Medium" in T.tyres_text(None)


def test_the_archive_gives_water_and_tyres(tmp_path):
    from coach_lmu.storage.db import Database
    db = Database(tmp_path / "x.db")
    db.conn.execute("INSERT INTO sessions (id, recording_path, source, track_name, track_length, vehicle_name, vehicle_class, session_type,"
                    " recorded_at) VALUES (1, 'a', 'x', 'T', 1000, 'C', 'GT3', 1, '2027-01-02 10:00:00'),"
                    " (2, 'b', 'x', 'T', 1000, 'C', 'GT3', 1, '2026-12-30 10:00:00')")
    for i, (sid, key, warm) in enumerate(((1, "C|T|1000|bagnato|Wet", 0), (1, "C|T|1000|bagnato|Medium", 1), (1, "D|T|1000|bagnato|Wet", 0),
                                          (2, "C|T|1000|bagnato|Wet", 0))):
        db.conn.execute("INSERT INTO lap_traces (session_id, key_id, game_session, lap_number, lap_time, data, track, warm)"
                        " VALUES (?, ?, 1, ?, 99.0, x'00', '{\"wet\": 0.35}', ?)", (sid, key, i, warm))
    assert db.laps_with_water("C", "T", 1000, CFG["rain"]["trusted_from"]) == [WaterLap(0.35, 99.0, "Wet")]
    db.close()


def test_live_rain_reaches_the_call(tmp_path):
    """The water and the tyres the game names, with the laps of the archive."""
    from coach_lmu.live_pipeline import LiveSession, ReferenceBundle
    from coach_lmu.sources.base import Compound, RaceFrame, ScoringSample, SessionInfo, SourceStatus
    from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
    from test_race import _Scripted, car
    events, k = [], 0
    for e in SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying", "flying"))).events:
        if isinstance(e, SourceStatus):
            continue
        events.append(replace(e, avg_path_wetness=0.35) if isinstance(e, ScoringSample) else e)
        if isinstance(e, SessionInfo):
            events.append(Compound("Medium", "Medium"))
        if isinstance(e, ScoringSample):
            k += 1
            events.append(RaceFrame(k * 0.2, 20000.0 - k * 0.2, None, 10, 5, 3000.0, 100.0, 100.0, 1.0, (car(1, True, laps=5 + k // 100, d=100.0, last=90.0, best=90.0),)))
    cfg = {**CFG, "hud": {**CFG["hud"], "live_queue_size": 0}}
    ups = []
    sess = LiveSession(_Scripted(events), cfg, ups.append, tmp_path / "r.clmu", None, plan=RACE,
                       analyze_fn=lambda ev: ReferenceBundle(None, [], "", tyres=KNOWN))
    sess.worker.offer_reference(ReferenceBundle(None, [], "", tyres=KNOWN))
    sess.start()
    sess.join(60)
    assert sess.worker.error is None
    assert any(u.wall is not None and u.wall.fit is not None and u.wall.fit.name == "Wet" and u.wall.fit.now for u in ups)
