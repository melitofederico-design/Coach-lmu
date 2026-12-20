import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")   # Qt tests run without a display

import pytest

from coach_lmu.sources.synthetic import SyntheticScenario, SyntheticSource


@pytest.fixture(scope="session")
def default_source() -> SyntheticSource:
    """Default synthetic session (generated once; tests must not mutate it)."""
    return SyntheticSource(SyntheticScenario())


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("COACH_LMU_DATA_DIR", str(tmp_path / "data"))
