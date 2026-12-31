"""The team's car while somebody else drives it (ADR-0033): what the game says, what is worked out, what is shown."""

from __future__ import annotations

from dataclasses import replace

import pytest

from coach_lmu.coaching import team_it as T
from coach_lmu.config import load_defaults
from coach_lmu.core.team import TeamWall
from coach_lmu.sources.base import RaceFrame
from coach_lmu.sources.team_watch import TeamView, TeamWatch
from lmu_fake import FakeLmu
from test_pitwall import AT, CFG, TEAM, L
from test_race import car

RACE = replace(TEAM, hours=3.0)


def follow(published=False, use=AT, obey=True, start_lap=0, dt=2.0, wall=None):
    """Three hours of A, A, B, seen once every ``dt`` seconds. (wall, [(real load, known load, lap)], calls, why it ended)"""
    w = wall or TeamWall(RACE, CFG)
    t, d, laps, energy, pit, last, fill, stops, begun, out = 0.0, 0.0, 0, 1.0, 0.0, -1.0, 1.0, 0, 0.0, []
    calls, total = [], 3 * 3600.0
    while t < total:
        who = "A" if stops < 2 else "B"
        lap_s = RACE.of(who).lap_s
        t += dt
        if pit > 0:
            pit -= dt
            if pit <= 0:
                energy = max(energy, fill)
        else:
            d, energy = d + dt / lap_s, energy - use[who] / 100 * dt / lap_s
        if energy <= 0:
            return w, out, calls, "empty"
        if d >= 1:
            d, laps, last, begun = d - 1, laps + 1, t - begun, t
            c = w.call
            if obey and c is not None and c.box == laps:
                stops, fill, pit = stops + 1, c.fill, 60.0
        me = replace(car(1, True, laps=laps, d=d * L, last=last, best=last, pits=pit > 0), stops=stops)
        f = RaceFrame(t, total - t, None, 10, 5, L, 0.0, 0.0, energy if published else 0.0, (me,))
        if laps < start_lap:
            continue
        now, changed = w.update(f, 0.0 if pit > 0 else 50.0, 0.0, "", False)
        if changed:
            calls.append(now)
        if pit <= 0:                                                           # while refuelling only the end counts
            out.append((energy, now.left, laps))
    return w, out, calls, "finish"


def test_the_load_is_worked_out_from_the_laps():
    w, seen, calls, end = follow()
    assert end == "finish" and w.wall.stops >= 2
    assert max(abs(a - b) for a, b, _ in seen) < 0.03                          # never a lap wrong
    assert {c.driver for c in calls} >= {"A", "B"} and not any(c.read for c in calls)
    assert "stima" in T.state(calls[-1], RACE)


def test_a_published_load_wins():
    more = {k: v * 1.06 for k, v in AT.items()}                                # the driver uses more than was written
    w, seen, calls, end = follow(published=True, use=more)
    assert end == "finish" and calls[-1].read
    assert max(abs(a - b) for a, b, lap in seen if lap > 1) < 1e-6
    assert "letta da LMU" in T.state(calls[-1], RACE)


def test_starting_late_asks_and_takes_what_is_typed():
    w = TeamWall(RACE, CFG)
    f = lambda k, laps, d=0.5: RaceFrame(k, 9000.0 - k, None, 10, 5, L, 0.0, 0.0, 0.0, (car(1, True, laps=laps, d=d * L, last=86.0, best=86.0),))
    now, _ = w.update(f(1, 20), 50.0, 0.0, "", False)
    assert now.left is None and now.call is None and T.NO_LOAD in T.state(now, RACE)
    w.set_load(0.5)
    now, changed = w.update(f(2, 20), 50.0, 0.0, "", False)
    assert changed and now.call.box == 20 + 20 + 1                             # 21 laps of 2.38 % from the middle of lap 21, a fifth kept
    w.set_driver("C")
    now, changed = w.update(f(3, 20), 50.0, 0.0, "", False)
    assert changed and now.driver == "C" and now.call.box < 41                 # he uses more


def test_the_watch_finds_the_car_and_never_the_people():
    game = FakeLmu()
    rows, si = game.obj.scoring.vehScoringInfo, game.obj.scoring.scoringInfo
    si.mNumVehicles, si.mSession, si.mGamePhase, si.mEndET, si.mLapDist, si.mInRealtime = 3, 10, 5, 3600.0, 3905.0, True
    for i, n in enumerate((b"Rival #1", b"Rival #2", b"Ours #397")):
        rows[i].mVehicleName, rows[i].mDriverName, rows[i].mPlace = n, b"Somebody", i + 1
    w = TeamWatch(game.view)
    v = w.read()
    assert v.driving and v.car == "Ours #397" and v.cars == ("Ours #397", "Rival #1", "Rival #2")
    game.obj.telemetry.playerHasVehicle = False                                # got out, and watching another car
    rows[2].mIsPlayer, rows[0].mIsPlayer = False, True
    rows[2].mTotalLaps = 12
    v = w.read()
    assert not v.driving and v.car == "Ours #397" and next(c for c in v.frame.cars if c.player).laps == 12
    assert sum(c.player for c in v.frame.cars) == 1 and "Somebody" not in repr(v)
    w.wanted = "Rival #2"
    assert w.read().car == "Rival #2"
    w.wanted = "Gone"
    assert w.read().frame is None and len(w.read().cars) == 3

    def closed():
        raise OSError
    assert TeamWatch(closed).read() == TeamView()


def test_who_has_to_save_to_make_the_same_stint():
    from coach_lmu.core.strategy import plan
    text = T.each_text(TEAM, plan(TEAM))
    assert "A: 41 giri a stint." in text and "B: 39 giri a stint, per farne 41 deve stare sotto 2,43% di energia a giro." in text
    assert T.each_text(replace(TEAM, each=()), plan(TEAM)) == ""


def test_the_card_in_the_window(tmp_path):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication
    from test_gui import _window
    QApplication.instance() or QApplication([])
    w = _window()
    w.settings.voice = False
    page = w.strategy
    page.race = RACE
    page._fill()
    assert page.each_boxes["B"][1].value() == 2.50 and "C: 38 giri" in page.each_note.text()
    grid = page.each_grid
    assert [grid.itemAtPosition(0, k).widget().text() for k in (1, 2, 3)] == ["Benzina a giro", "Energia a giro", "Tempo sul giro"]
    assert grid.itemAtPosition(2, 2).widget() is page.each_boxes["B"][1]
    page.each_boxes["D"][1].setValue(2.70)
    assert ("D", 0.0, 2.70, 0.0) in page.race.each and "D: 36 giri" in page.each_note.text()
    page.drivers.setPlainText("A\nB\nD")
    assert list(page.each_boxes) == ["A", "B", "D"] and page.each_boxes["D"][1].value() == 2.70
    f = RaceFrame(5.0, 9000.0, None, 10, 5, L, 0.0, 0.0, 0.0, (car(1, True, laps=20, d=100.0, last=86.0, best=86.0),))
    seen = TeamView(f, ("Ours", "Rival"), "Ours", False, 50.0)
    w._on_team(seen)
    assert not page.team.isHidden() and T.NO_LOAD in page.team.state.text() and "Muretto squadra" in w.live_state.text()
    page.team.fix.click()                                                      # nothing typed
    assert w._team.load.left is None
    page.team.load.setValue(50)
    page.team.fix.click()
    w._on_team(replace(seen, frame=replace(f, et=6.0)))
    assert "Muretto, giro 21" in page.team.call.text() and "50%" in page.team.state.text()
    w._on_team(replace(seen, driving=True))
    assert page.team.isHidden()                                                # the HUD does it now
    w._on_team(TeamView(cars=("Ours", "Rival")))
    assert T.NO_CAR in page.team.state.text()
    w._on_team(TeamView())
    assert page.team.isHidden() and "Muretto" not in w.live_state.text()
    w.close()


def test_the_plan_is_exported_with_the_team(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication, QFileDialog, QLabel
    from coach_lmu.ui.plan_sheet import PlanSheet
    from test_gui import _window
    from test_look import _cut
    app = QApplication.instance() or QApplication([])
    page = _window().strategy
    page.race = replace(TEAM, rain_from=247.0, start="13.30", drivers="Anna Bianchi\nLuca Verdi\nZoe Neri\nUgo Rossi",
                        each=(("Luca Verdi", 2.53, 2.50, 87.0),))
    page._fill()
    s = PlanSheet("Mustang · Indianapolis", page.race, page.plan, page._rain())
    img = s.image()
    assert img.width() == 2480 and img.height() > 1600
    s.show()
    assert _cut(s) == []
    texts = [w.text() for w in s.findChildren(QLabel)]
    for t in ("Anna Bianchi", "Ugo Rossi", "2,50%", "1:27,0", "fino a 39 giri"):
        assert t in texts, t
    assert any("13:30" in t for t in texts) and any("Pioggia prevista" in t for t in texts)
    for name, kind, magic in (("a.png", "", b"\x89PNG"), ("b", "PDF (*.pdf)", b"%PDF"), ("c.txt", "", "PIANO".encode())):
        monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, n=name, k=kind: (str(tmp_path / n), k))
        page.save_btn.click()
        out = tmp_path / (name if "." in name else name + ".pdf")
        assert out.read_bytes().startswith(magic) and out.name in page.said.text()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path / "gone" / "x.pdf"), ""))
    page.save_btn.click()
    assert "Non sono riuscito" in page.said.text()
    page.image_btn.click()
    assert not app.clipboard().image().isNull()
