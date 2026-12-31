"""The pit wall (ADR-0031): whole races driven lap by lap, with the driver doing what it says, or not."""

from __future__ import annotations

import random
from dataclasses import replace

import pytest

from coach_lmu.coaching import pitwall_it as T
from coach_lmu.coaching.pitwall_it import WallCoach
from coach_lmu.config import load_defaults
from coach_lmu.core.pitwall import Call, Lico, PitWall
from coach_lmu.core.race import RaceTracker
from coach_lmu.core.strategy import Race
from coach_lmu.sources.base import RaceCar, RaceFrame

CFG = load_defaults()
L = 3905.0
RACE = Race(hours=8, lap_s=86.3, fuel_l=2.41, energy_pct=2.38, tank_l=103, stop_s=45, refuel_s=40, reserve_laps=0.2, tyre_s=12,
            drivers="A\nB\nC\nD", double=True)
rnd = random.Random(3)
E, P = [rnd.gauss(0, 0.035) for _ in range(500)], [rnd.gauss(0, 0.6) for _ in range(500)]


def drive(r=RACE, use=lambda lap: 2.38, pace=lambda lap: 86.3, obey=True, hours=None, dt=4.0, sc=(0, 0), session=10):
    """(why it ended, laps, stops, [(lap, said)], calls)"""
    tracker, wall, coach = RaceTracker(CFG["race"]), PitWall(r, CFG["pit_wall"]), WallCoach(CFG["pit_wall"])
    total = (hours or r.hours) * 3600
    t = d = start = pit = lead = 0.0
    laps, stops, energy, fuel, fill, last, best = 0, 0, 1.0, 103.0, 1.0, -1.0, -1.0
    said, calls = [], []
    while True:
        c = wall.call
        save = c.lico.save if c and c.lico and obey else 0.0
        lap_s = pace(laps + 1) + r.lico_cost_s * save / (r.lico_save_pct / 100)
        in_lane = pit > 0 or bool(c and c.box == laps + 1 and d + dt / lap_s >= 1)
        crossed = False
        if pit > 0:
            pit -= dt
            if pit <= 0:
                energy, fuel = max(energy, fill), max(fuel, 103 * fill)
        else:
            part = use(laps + 1) * (1 - save) * dt / lap_s
            d, energy, fuel = d + dt / lap_s, energy - part / 100, fuel - part * 1.0126
        t, lead = t + dt, lead + dt / 85.0
        if energy <= 0:
            return "empty", laps, stops, said, calls
        if d >= 1:
            d, laps, last, start, crossed = d - 1, laps + 1, t - start, t, True
            best = last if best < 0 else min(best, last)
            if t >= total:
                return "finish", laps, stops, said, calls
        cars = (RaceCar(1, True, "GT3", 2, laps, d * L, 50, last, best, in_lane, 0, 0, 0, 0),
                RaceCar(2, False, "GT3", 1, int(lead), lead % 1 * L, 50, 85.0 if lead > 1 else -1, 85.0 if lead > 1 else -1, False, 0, 0, 500, 0))
        f = RaceFrame(t, max(0.0, total - t), None, session, 6 if sc[0] <= t < sc[1] else 5, L, fuel, 103.0, energy, cars)
        if wall.update(f, tracker.update(f)):
            calls.append(wall.call)
            said += [(laps + 1, x) for x in coach.on_call(wall.call, wall.stops)]
        if crossed and c and c.box == laps and pit <= 0:
            stops, fill = stops + 1, c.fill
            pit = r.standing(stops) + r.refuel_s * max(0.0, fill - energy)


def test_a_race_that_goes_to_plan():
    end, laps, stops, said, calls = drive()
    assert (end, laps, stops) == ("finish", 327, 7)
    assert not calls[0].measured and calls[0].box == 41 and calls[0].stops_left == 7
    boxes = [(lap, x) for lap, x in said if x.startswith("Box")]
    assert len(boxes) == 14                                                    # two calls for each stop
    first = [x for lap, x in boxes[:4]]
    assert first == ["Box tra 2 giri. Solo benzina.", "Box alla fine di questo giro. Solo benzina.",
                     "Box tra 2 giri. Benzina e gomme.", "Box alla fine di questo giro. Benzina e gomme."]
    assert next(c for c in calls if c.lap == 42).driver == "B" and calls[0].driver is None


@pytest.mark.parametrize("kw", [
    dict(use=lambda n: 2.37 + E[n], pace=lambda n: 86.3 + P[n]),
    dict(use=lambda n: 2.46 + E[n], pace=lambda n: 86.3 + P[n]),
    dict(use=lambda n: 2.44 + E[n], obey=False),
    dict(use=lambda n: 2.37 + E[n] - (0.25 if 100 <= n <= 160 else 0), pace=lambda n: 86.3 + P[n] + (11 if 100 <= n <= 160 else 0)),
    dict(hours=6, use=lambda n: 2.40 + E[n], pace=lambda n: 87 + P[n]),
    dict(hours=2.2, use=lambda n: 2.38 + E[n]),
    dict(use=lambda n: 2.60 + E[n], hours=4),
], ids=["real spread", "thirsty", "never saves", "rain", "six hours", "short", "far from plan"])
def test_it_always_reaches_the_flag_and_does_not_chatter(kw):
    end, laps, stops, said, _ = drive(**kw)
    assert end == "finish"
    assert len(said) <= 6 * max(1, stops) + 4, said                            # about six short sentences per stint of an hour
    assert all(len(x) < 100 for _, x in said)


def test_saving_takes_a_stop_away_and_is_worth_it():
    thirsty = dict(use=lambda n: 2.44 + E[n])
    good, bad = drive(**thirsty), drive(**thirsty, obey=False)
    assert good[2] < bad[2] and good[1] >= bad[1]
    assert any(x.startswith("Fai lico. Obiettivo 2,") for _, x in good[3])


def test_a_different_consumption_moves_the_stop_and_says_why():
    said = drive(use=lambda n: 2.38 if n < 15 else 2.62, r=replace(RACE, lico_save_pct=0.1), hours=3)[3]
    moved = [x for lap, x in said if "Sosta al giro" in x and lap < 41]
    assert moved and all(x.startswith("Consumi più del previsto. Sosta al giro ") for x in moved)


def test_safety_car():
    out = [x for _, x in drive(hours=3, sc=(900, 1200))[3] if "Safety" in x]
    assert out == ["Safety car. Resta fuori, è presto per fermarsi."] or out == ["Safety car. Se la corsia box è aperta, fermati adesso."]
    base = Call(35, 90, 2, 41, (30, 41), 1.0, False, None, 2.4, True, None, True, True)
    assert "fermati adesso" in WallCoach(CFG["pit_wall"]).on_call(base, 0)[0]
    assert "Resta fuori" in WallCoach(CFG["pit_wall"]).on_call(replace(base, window=(38, 41)), 0)[0]


def test_starting_in_the_middle_of_the_race_takes_the_stops_from_the_game():
    tracker, wall = RaceTracker(CFG["race"]), PitWall(RACE, CFG["pit_wall"])
    cars = (RaceCar(1, True, "GT3", 1, 90, 100, 50, 86, 86, False, 0, 0, 0, 0, stops=1),)
    f = RaceFrame(7800, 21000, None, 10, 5, L, 95, 103.0, 0.9, cars)
    assert wall.update(f, tracker.update(f)) and wall.stops == 1 and wall.call.tyres and wall.call.driver == "B"


def test_live_session_says_it_shows_it_and_keeps_it(tmp_path):
    from coach_lmu.live_pipeline import LiveSession
    from coach_lmu.sources.base import SourceStatus, TelemetrySample
    from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource
    from test_race import _Scripted, car
    events, k = [], 0
    for e in SyntheticSource(SyntheticScenario(laps=("out", "flying", "flying"))).events:
        if isinstance(e, SourceStatus):
            continue
        events.append(e)
        if isinstance(e, TelemetrySample) and (k := k + 1) % 20 == 0:
            t = k * 0.01                                                       # one lap of load left, an hour to go
            events.append(RaceFrame(t, 3600.0 - t, None, 10, 5, 3000.0, 3.0, 100.0, 0.03,
                                    (car(1, True, laps=5, d=100.0),)))
    cfg = {**CFG, "hud": {**CFG["hud"], "live_queue_size": 0}}
    ups, log = [], []
    sess = LiveSession(_Scripted(events), cfg, ups.append, tmp_path / "r.clmu", None, analyze_fn=lambda ev: None, plan=RACE, wall_log=log.append)
    sess.start()
    sess.join(60)
    assert sess.worker.error is None
    assert [s.text for u in ups for s in u.says if s.reason == "wall"] == ["Box alla fine di questo giro. Solo benzina."]
    assert any(u.wall is not None and u.wall.box == 6 for u in ups)
    assert log and "box=6" in log[0]


def test_only_in_a_race():
    assert drive(hours=0.5, session=1)[4] == []


def test_texts():
    c = Call(36, 292, 7, 41, (39, 41), 0.98, True, "B", 2.41, True, Lico(0.015, 2.36, True, 6))
    assert T.stop_line(c) == "Box alla fine del giro 41, tra 5 giri" and T.detail(c) == "Carica al 98%, gomme nuove"
    assert T.pace_line(c) == "Lico: 2,36% a giro, ora 2,41"
    text = T.panel(c)
    assert "7 soste" in text and "dal giro 39 al 41" in text and "sale B" in text
    assert T.stop_line(replace(c, box=None)) == "Arrivi in fondo senza soste" and T.panel(None) == ""
    assert "questo" in T.stop_line(replace(c, box=36))


#: B and C use more than A and D: their stints are shorter.
TEAM = replace(RACE, each=(("A", 2.41, 2.38, 86.3), ("B", 2.53, 2.50, 87.0), ("C", 2.63, 2.60, 86.0)))
AT = {"A": 2.38, "B": 2.50, "C": 2.60, "D": 2.38}


def test_every_driver_has_his_own_stint_in_the_plan():
    from coach_lmu.core.strategy import plan
    p = plan(TEAM)
    assert {s.driver: s.laps for s in p.stints[:8]} == {"A": 41, "B": 39, "C": 38, "D": 41}
    assert sum(s.laps for s in p.stints) == p.laps
    same = plan(replace(RACE, each=(("A", 2.41, 2.38, 86.3),)))
    assert (same.laps, same.stops, [s.window for s in same.stints]) == (plan(RACE).laps, plan(RACE).stops, [s.window for s in plan(RACE).stints])
    again = Race.load(TEAM.as_dict() | {"each": [["A", 2.41, 2.38, 86.3], ["B", "x", 1, 1], ["", 1, 1, 1], 3, ["C", -1, 0, 0]]})
    assert again.each == (("A", 2.41, 2.38, 86.3),)


def test_the_wall_follows_the_drivers():
    """The one at the wheel changes at every other stop, and so does what a lap takes."""
    from coach_lmu.core.strategy import plan
    ends, t = [], 0
    for s in plan(TEAM).stints:
        t += s.laps
        ends.append((t, s.driver))
    use = lambda n: AT[next((d for e, d in ends if n <= e), "D")]
    end, laps, stops, said, calls = drive(r=TEAM, use=use, obey=False)
    assert end == "finish" and stops == plan(TEAM).stops and abs(laps - plan(TEAM).laps) <= 3
    first = [c for c in calls if c.lap == 83]
    assert first and first[0].box == 82 + 39                                   # already B's stint, before measuring it
    wall = PitWall(TEAM, CFG["pit_wall"])
    assert wall.at_the_wheel == "A"
    wall.driver = "C"                                                          # said by hand
    assert wall.at_the_wheel == "C"
