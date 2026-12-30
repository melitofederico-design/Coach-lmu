"""Local data locations. Everything stays on this machine."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ENV_OVERRIDE = "COACH_LMU_DATA_DIR"


def data_dir() -> Path:
    override = os.environ.get(ENV_OVERRIDE)
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "CoachLMU"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "CoachLMU"
    return base


def recordings_dir() -> Path:
    return data_dir() / "recordings"


def reports_dir() -> Path:
    return data_dir() / "reports"


def database_path() -> Path:
    return data_dir() / "coach.db"


def user_config_path() -> Path:
    return data_dir() / "config.toml"


def ensure_dirs() -> None:
    for d in (data_dir(), recordings_dir(), reports_dir()):
        d.mkdir(parents=True, exist_ok=True)


def new_recording() -> Path:
    """A name of its own also for two recordings started in the same second."""
    import time
    stamp = time.strftime("session-%Y%m%d-%H%M%S")
    path, n = recordings_dir() / f"{stamp}.clmu", 2
    while path.exists():
        path, n = recordings_dir() / f"{stamp}-{n}.clmu", n + 1
    return path


def append_crash_log(text: str) -> Path | None:
    """Append a traceback to crash.log in the data folder (never raises)."""
    import time
    try:
        ensure_dirs()
        p = data_dir() / "crash.log"
        with p.open("a", encoding="utf-8") as f:
            f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')}\n{text}")
        return p
    except OSError:
        return None


def append_wall_log(text: str) -> None:
    """What the pit wall worked out at every lap: numbers, and the names typed in the plan. Never leaves the PC."""
    import time
    ensure_dirs()
    with (data_dir() / "muretto.log").open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")


def append_rival_log(text: str) -> None:
    """One line per session on the other cars' data (counts and rates only: no names, no ids)."""
    import time
    ensure_dirs()
    with (data_dir() / "rivals.log").open("a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {text}\n")
