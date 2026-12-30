"""The setups saved by the driver in LMU's own folder. Read-only: nothing here ever writes there (ADR-0018)."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from coach_lmu.core.carsetup import CarSetup, parse

ENV_OVERRIDE = "COACH_LMU_SETUPS_DIR"
_MAX_BYTES = 200_000


@dataclass(frozen=True)
class SavedSetup:
    folder: str                   # the game's track folder
    name: str
    modified: float               # epoch seconds
    setup: CarSetup
    raw: bytes = field(default=b"", repr=False)                  # the file as it is, to give it back identical

    @property
    def ref(self) -> str:
        return f"{self.folder}/{self.name}"


def setups_dir() -> Path | None:
    override = os.environ.get(ENV_OVERRIDE)
    if override:
        return Path(override)
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
            steam = Path(winreg.QueryValueEx(k, "SteamPath")[0])
        text = (steam / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    libraries = [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    for lib in [*libraries, steam]:
        d = lib / "steamapps" / "common" / "Le Mans Ultimate" / "UserData" / "player" / "Settings"
        if d.is_dir():
            return d
    return None


def in_game_folder(path: Path) -> bool:
    root = setups_dir()
    return root is not None and path.resolve().is_relative_to(root.resolve())


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")                      # what the game writes
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")   # some shared files


def saved_setups() -> list[SavedSetup]:
    """Every readable setup, newest first."""
    root = setups_dir()
    if root is None:
        return []
    out = []
    try:
        files = list(root.glob("*/*.svm"))
    except OSError:
        return []
    for p in files:
        try:
            st = p.stat()
            if st.st_size > _MAX_BYTES:
                continue
            raw = p.read_bytes()
            s = parse(_decode(raw))
        except OSError:
            continue
        if s is not None:
            out.append(SavedSetup(p.parent.name, p.stem, st.st_mtime, s, raw))
    return sorted(out, key=lambda x: (-x.modified, x.ref))
