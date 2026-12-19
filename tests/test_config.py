import pytest

from coach_lmu.config import ConfigError, load_config, load_defaults, merge


def test_defaults_contain_brief_thresholds():
    c = load_defaults()
    assert c["metrics"]["brake_on_threshold"] == 0.05
    assert c["metrics"]["brake_on_min_duration_s"] == 0.100
    assert c["metrics"]["throttle_on_threshold"] == 0.10
    assert c["corners"]["merge_distance_m"] == 50.0
    assert c["resample"]["step_m"] == 1.0
    assert c["lap_filter"]["min_sample_fraction"] == 0.95
    assert c["reference"]["min_valid_laps"] == 3
    assert c["reference"]["ideal_junction_max_dv_kmh"] == 3.0
    assert c["braking_margin"]["max_shift_m"] == 5.0
    assert c["coaching"]["inconsistent_brake_std_m"] == 8.0
    assert c["hud"]["reaction_time_s"] == 0.2
    assert c["hud"]["flash_duration_s"] == 1.5
    assert c["rest"]["max_requests_per_s"] <= 1.0
    assert c["rest"]["enabled"] is False


def test_user_override_merges_and_coerces(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text("[hud]\nreaction_time_s = 1\n", encoding="utf-8")
    c = load_config(f)
    assert c["hud"]["reaction_time_s"] == 1.0 and isinstance(c["hud"]["reaction_time_s"], float)
    assert c["hud"]["flash_duration_s"] == 1.5


@pytest.mark.parametrize("override", [
    {"nope": {"x": 1}},
    {"hud": {"nope": 1}},
    {"hud": {"reaction_time_s": "fast"}},
    {"hud": {"audio_only": 1}},
])
def test_invalid_override_rejected(override):
    with pytest.raises(ConfigError):
        merge(load_defaults(), override)


def test_missing_user_file_uses_defaults(tmp_path):
    assert load_config(tmp_path / "missing.toml") == load_defaults()
