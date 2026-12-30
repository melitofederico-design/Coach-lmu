import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # Qt tests run without a display

import functools

import pytest

from coach_lmu import config as _config

_defaults = _config.load_defaults


@functools.wraps(_defaults)
def _no_warm_up():
    """The synthetic sessions of the tests are short: every lap counts. test_warmup.py uses the real value."""
    cfg = _defaults()
    cfg["lap_filter"]["warmup_laps"] = 0
    return cfg


_config.load_defaults = _no_warm_up

from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource


@pytest.fixture(scope="session", autouse=True)
def qt_app():
    """One application for the whole run, with the app's own rule: garbage collection on the GUI thread only."""
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError:
        yield None
        return
    from coach_lmu.ui.gui_gc import ensure_gui_gc
    app = QApplication.instance() or QApplication([])
    ensure_gui_gc()
    yield app


@pytest.fixture(scope="session")
def default_source() -> SyntheticSource:
    """Default synthetic session (generated once; tests must not mutate it)."""
    return SyntheticSource(SyntheticScenario())


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_LMU_DATA_DIR", str(tmp_path / "data"))
