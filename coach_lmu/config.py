"""Configuration loading: packaged defaults merged with an optional user file."""

from __future__ import annotations

import copy
import tomllib
from importlib import resources
from pathlib import Path
from typing import Any

Config = dict[str, dict[str, Any]]


class ConfigError(ValueError):
    """Raised for unknown sections/keys or mistyped values in a user config."""


def load_defaults() -> Config:
    text = resources.files("coach_lmu").joinpath("default_config.toml").read_text("utf-8")
    return tomllib.loads(text)


def merge(base: Config, override: dict[str, Any]) -> Config:
    """Return base updated with override; unknown keys and type changes are errors."""
    result = copy.deepcopy(base)
    for section, values in override.items():
        if section not in result or not isinstance(values, dict):
            raise ConfigError(f"unknown config section: {section!r}")
        for key, value in values.items():
            if key not in result[section]:
                raise ConfigError(f"unknown config key: {section}.{key}")
            default = result[section][key]
            if isinstance(default, bool) != isinstance(value, bool) or not isinstance(
                value, (type(default), int) if isinstance(default, float) else type(default)
            ):
                raise ConfigError(f"wrong type for {section}.{key}: {value!r}")
            result[section][key] = float(value) if isinstance(default, float) else value
    return result


def load_config(user_file: Path | None = None) -> Config:
    config = load_defaults()
    if user_file is not None and user_file.exists():
        with user_file.open("rb") as fh:
            config = merge(config, tomllib.load(fh))
    return config


def config_problem(user_file: Path) -> str:
    """Why the user's file cannot be used; empty when it can."""
    try:
        load_config(user_file)
        return ""
    except (OSError, ValueError) as exc:                 # ConfigError, bad TOML and bad text are ValueErrors
        return str(exc)


def safe_config(user_file: Path) -> Config:
    """The user's settings, or the defaults when a mistake in the file makes it unusable (the app says so at start)."""
    return load_defaults() if config_problem(user_file) else load_config(user_file)
