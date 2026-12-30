"""The look of the app (ADR-0027): nothing cut off, nothing on top of something else, the track never mirrored."""

from __future__ import annotations

import os
import re
from pathlib import Path

import numpy as np
import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QFontDatabase, QFontMetrics  # noqa: E402

from coach_lmu.ui import theme  # noqa: E402
from coach_lmu.ui.charts import fit_wide  # noqa: E402
from test_gui import _record, _wait, _window, app  # noqa: E402,F401

SMALLEST = (1280, 680)               # a 1920 x 1080 screen at 150%, less the title bar


@pytest.fixture
def themed(app):  # noqa: F811
    # without a screen Qt does not see the fonts of Windows: load the ones the app uses there
    for name in ("bahnschrift.ttf", "segoeui.ttf", "seguisb.ttf"):
        path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / name
        if path.exists():
            QFontDatabase.addApplicationFont(str(path))
    theme.apply_theme(app)
    yield app
    app.setStyleSheet("")


def _keep(w, name: str) -> None:
    """Pictures of the pages, for who wants to look at them (the Windows build does)."""
    out = os.environ.get("COACH_LMU_SHOTS")
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        w.grab().save(str(Path(out) / f"{name}.png"))


def _loaded(app, laps="7"):  # noqa: F811
    _record(397, laps=laps)
    w = _window()
    w.resize(*SMALLEST)
    w.show()
    w.load_latest()
    assert _wait(app, lambda: w.home_result is not None and not w.busy)
    return w


def _cut(w) -> list[str]:
    """Texts on screen in less room than they need."""
    out = []
    for x in w.findChildren(QtWidgets.QWidget):
        if not x.isVisible() or not isinstance(x, (QtWidgets.QLabel, QtWidgets.QPushButton)) or not x.text():
            continue
        if isinstance(x, QtWidgets.QLabel) and x.wordWrap():
            bad = x.height() < x.heightForWidth(x.width()) - 1
        else:
            bad = x.width() < x.sizeHint().width() - 1 or x.height() < x.sizeHint().height() - 3
        if bad:
            out.append(f"{x.text()!r}: {x.size().toTuple()} needs {x.sizeHint().toTuple()}")
    return out


@pytest.mark.parametrize("data", [False, True])
def test_no_text_is_cut_in_the_smallest_window(themed, data):
    w = _loaded(themed) if data else _window()
    w.resize(*SMALLEST)
    w.show()
    for page in (0, 6, 1, 7, 2, 3, 4, 5):
        w.go(page)
        assert _wait(themed, lambda: not w.busy)
        for _ in range(5):
            themed.processEvents()
        _keep(w, f"{page}-{'data' if data else 'empty'}")
        assert _cut(w.pages.currentWidget()) == [], (page, theme.FAMILY)


def test_there_are_real_letters_to_measure(themed):
    """With no font at all every letter is a square, and the tests on the widths mean nothing."""
    fm = QFontMetrics(theme.px_font(40))
    assert fm.horizontalAdvance("i") < fm.horizontalAdvance("M")
    if os.name == "nt":
        assert theme.FAMILY in QFontDatabase.families(), QFontDatabase.families()


def test_home_callouts_cover_neither_the_road_nor_each_other(themed):
    w = _loaded(themed)
    for size in (SMALLEST, (1440, 900), (1920, 1040)):
        w.resize(*size)
        for _ in range(5):
            themed.processEvents()
        m = w.home.map
        boxes = [r for _n, r in m._places()] + m._labels()
        assert len(m._places()) == len(m.calls) > 0
        assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[i + 1:])
        _d, pts = m._points()
        assert not any(r.contains(float(x), float(y)) for r in boxes for x, y in pts)
        assert not m.grab().isNull()
    seen = []
    m.corner_clicked.connect(seen.append)
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    n, r = m._places()[0]
    m.mousePressEvent(QMouseEvent(QEvent.Type.MouseButtonPress, r.center(), QPointF(m.mapToGlobal(r.center())), Qt.MouseButton.LeftButton,
                                  Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
    assert seen == [n] and w.pages.currentIndex() == 1 and w.analysis.selected == n


def test_strategy_with_rain_is_not_cut(themed):
    from dataclasses import replace
    from test_rain import KNOWN, RACE
    w = _window()
    w.resize(*SMALLEST)
    w.show()
    w.go(7)
    assert _wait(themed, lambda: not w.busy)
    w.strategy.race, w.strategy.view.tyres = replace(RACE, rain_from=260.0), KNOWN
    w.strategy._fill()
    for _ in range(9):
        themed.processEvents()
    _keep(w.strategy, "strategy-rain")
    assert _cut(w.strategy) == []


def test_pit_wall_on_the_hud_and_in_the_window(themed):
    from coach_lmu.coaching import pitwall_it as T
    from coach_lmu.core.pitwall import Call, Lico
    from coach_lmu.ui.overlay import Overlay, OverlaySettings
    from coach_lmu.ui.live_panel import LivePanel
    push = Call(36, 292, 7, 41, (39, 41), 0.98, True, "B", 2.38, True)
    save = Call(141, 292, 7, 141, (139, 141), 0.98, True, "B", 2.41, True, Lico(0.015, 2.36, True, 6))
    from coach_lmu.core.rain import Fit
    rain = Call(260, 60, 2, 260, (260, 260), 1.0, True, None, 2.38, True, fit=Fit("Medium", 12.3, True))
    end = Call(290, 38, 0, None, None, 0, False, None, 2.38, True)
    o = Overlay(OverlaySettings())
    e = o.elements["wall"]
    for i, c in enumerate((push, save, end, rain)):
        o.set_wall(c)
        for text, px, room in ((T.stop_line(c), 21, 328), (T.detail(c), 18, 328), (T.pace_line(c), 20, 328)):
            assert QFontMetrics(theme.px_font(px)).horizontalAdvance(text) <= room, text
        _keep(e, f"hud-wall-{i}")
        assert not e.grab().isNull()
    off = Overlay(OverlaySettings(pit_wall=False))
    off.setVisible(True)
    off.set_wall(push)
    assert not off.elements["wall"].isVisible()
    o.setVisible(True)
    assert e.isVisible()
    o.set_wall(None)
    assert not e.isVisible()                                 # the race is over
    p = LivePanel(OverlaySettings())
    p.set_wall(save)
    assert not p.wall.isHidden() and "Lico" in p.wall.text()
    p.set_wall(None)
    assert p.wall.isHidden()
    o.close(), off.close()


def test_the_track_is_turned_but_never_mirrored():
    t = np.linspace(0, 2 * np.pi, 50, endpoint=False)
    area = lambda x, y: float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    for sx, sz in ((100.0, 900.0), (900.0, 100.0)):
        x, z = sx * np.cos(t), sz * np.sin(t)
        p = fit_wide(x, z, QRectF(0, 0, 800, 300))
        assert area(x, z) * area(p[:, 0], p[:, 1]) < 0              # screen y points down: the sign flips once
        assert np.ptp(p[:, 0]) > np.ptp(p[:, 1])                    # and it lies along the window


def test_no_text_is_cut_where_there_is_more_to_say(themed, tmp_path, monkeypatch):
    """Two sessions with their setup files, and a race with a lift and coast plan."""
    from test_setup import svm
    folder = tmp_path / "Settings" / "Synthetic Ring"
    folder.mkdir(parents=True)
    monkeypatch.setenv("COACH_LMU_SETUPS_DIR", str(tmp_path / "Settings"))
    mine = folder / "mine.svm"
    mine.write_bytes(svm(car="Synthetic_GT3 GT3", bias=22).encode("cp1252"))
    os.utime(mine, (1.7e9, 1.7e9))
    w = _loaded(themed)
    mine.write_bytes(svm(car="Synthetic_GT3 GT3", bias=23).encode("cp1252"))
    _record(2, laps="7")
    w.load_latest()
    assert _wait(themed, lambda: not w.busy and w.result[0] == 2)
    s = w.strategy
    for key, v in (("hours", 4), ("lap_s", 85.6), ("fuel_l", 2.39), ("energy_pct", 2.36), ("tank_l", 103)):
        s.boxes[key].setValue(v)
    assert s.headline.text() == "Fai lico: 3 soste invece di 4" and len(s.chart.plans) == 2
    assert [p.stops for _n, p in s.chart.plans] == [3, 4] and s.chart.plans[0][1].laps == s.advice.laps
    s._edit(True)
    w.sessions.table.selectRow(0)
    for page in (7, 2, 3, 4):
        w.go(page)
        assert _wait(themed, lambda: not w.busy)
        for _ in range(5):
            themed.processEvents()
        _keep(w, f"{page}-more")
        assert _cut(w.pages.currentWidget()) == [], (page, theme.FAMILY)
    assert w.trials.left.isVisibleTo(w.trials) and w.progress.chart_card.isVisibleTo(w.progress)
    s.boxes["hours"].setValue(24)                                    # many stints: still drawn, nothing raises
    assert len(s.chart.plans[0][1].stints) > 20 and not s.chart.grab().isNull()


def test_the_hud_can_be_read_against_a_white_sky():
    from coach_lmu.ui.overlay import FLASH_COLORS, PLATE, OverlaySettings
    seen = OverlaySettings().opacity                                 # the whole window fades, letters too
    over = lambda c, a: [a * v + (1 - a) for v in c]
    lin = lambda c: sum(k * (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for k, v in zip((0.2126, 0.7152, 0.0722), c))
    rgb = lambda c: (c.redF(), c.greenF(), c.blueF())
    back = lin(over(over(rgb(PLATE), PLATE.alphaF()), seen))
    ratio = lambda c: (lin(over(rgb(c), seen)) + 0.05) / (back + 0.05)
    assert ratio(theme.TEXT) >= 4.5 and ratio(theme.MUTED) >= 4.5
    for c in (theme.GAIN, theme.LOSS, *FLASH_COLORS.values()):       # large letters
        assert ratio(c) >= 3.0, (c.name(), ratio(c))


def test_an_empty_app_says_what_to_do(themed):
    w = _window()
    w.show()
    assert w.home.steps.isVisible() and not w.home.times.isVisible() and "riscaldamento" in w.home.steps.accessibleName()
    w.go(1)
    assert w.analysis.empty.isVisible() and "Sessioni" in w.analysis.empty.accessibleName()
    w.go(6)
    assert w.engineer.empty.isVisible() and not w.engineer.empty.grab().isNull()
    for i, page in ((2, w.progress), (3, w.trials), (4, w.sessions)):
        w.go(i)
        assert _wait(themed, lambda: not w.busy)
        assert page.empty.isVisible() and page.empty.steps


def test_texts_can_be_read():
    def light(c: QColor) -> float:
        v = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]

    def contrast(a: QColor, b: QColor) -> float:
        hi, lo = sorted((light(a), light(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)
    for back in (theme.BG, theme.SIDE, theme.PANEL, theme.PANEL2):
        for text in (theme.TEXT, theme.MUTED, theme.DIM, theme.GAIN, theme.LOSS, theme.REF, theme.WARN, theme.ACCENT):
            assert contrast(text, back) >= 4.5, (text.name(), back.name())
    assert contrast(theme.ON_ACCENT, theme.ACCENT) >= 4.5
    assert not re.search(r"\$\w", theme._style("x"))
