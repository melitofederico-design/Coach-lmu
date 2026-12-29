"""In-app updates from the project's GitHub releases (ADR-0014). No Qt.

The only network access of the app. It asks GitHub for the latest release
and, on the user's click, downloads its installer. No telemetry, setting or
identifier is sent. The installer runs only if its size and SHA-256 match
what GitHub publishes for that file.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from coach_lmu import __version__

REPO = "melitofederico-design/Coach-lmu"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
_SETUP_NAME = re.compile(r"CoachLMU-Setup-\d+(\.\d+)*\.exe")
_MAX_BYTES = 600 * 1024 * 1024


class UpdateError(RuntimeError):
    """Message in Italian, shown to the user."""


@dataclass(frozen=True)
class Update:
    version: str
    name: str
    url: str
    size: int
    sha256: str
    notes: str = ""


def parse_version(text: str) -> tuple[int, ...]:
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)", text.strip())
    if m is None:
        raise ValueError(f"not a version: {text!r}")
    return tuple(int(p) for p in m.group(1).split("."))


def _open(url: str, timeout: float):
    req = urllib.request.Request(url, headers={"User-Agent": "CoachLMU", "Accept": "application/vnd.github+json"
                                               if url == API_URL else "application/octet-stream"})
    return urllib.request.urlopen(req, timeout=timeout)


def parse_release(data: dict, current: str = __version__) -> Update | None:
    """The update described by a GitHub release, or None when it is not newer than ``current``."""
    try:
        version = data["tag_name"].lstrip("v")
        if data.get("draft") or data.get("prerelease") or parse_version(version) <= parse_version(current):
            return None
        asset = next(a for a in data["assets"] if _SETUP_NAME.fullmatch(a["name"]))
        algo, _, digest = (asset.get("digest") or "").partition(":")
        url, size = asset["browser_download_url"], int(asset["size"])
    except (KeyError, TypeError, ValueError, AttributeError, StopIteration) as exc:
        raise UpdateError("la versione pubblicata non è leggibile") from exc
    if not url.startswith(DOWNLOAD_PREFIX) or algo != "sha256" or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise UpdateError("la versione pubblicata non è verificabile")
    if not 0 < size <= _MAX_BYTES:
        raise UpdateError("la dimensione dell'aggiornamento non è valida")
    return Update(version, asset["name"], url, size, digest, data.get("body") or "")


def check(current: str = __version__, opener=_open) -> Update | None:
    try:
        with opener(API_URL, 10.0) as r:
            data = json.loads(r.read(2_000_000))
    except (OSError, ValueError) as exc:
        if getattr(exc, "code", None) == 404:
            return None                                      # nothing published yet
        raise UpdateError("GitHub non risponde: controlla la connessione e riprova") from exc
    return parse_release(data, current)


def download(up: Update, folder: Path, progress: Callable[[int], None] = lambda pct: None, opener=_open) -> Path:
    """Fetch and verify the installer. Nothing unverified ever gets the final name."""
    folder.mkdir(parents=True, exist_ok=True)
    clean(folder)
    out, part = folder / up.name, folder / (up.name + ".part")
    h, done, last = hashlib.sha256(), 0, -1
    try:
        with opener(up.url, 30.0) as r, part.open("wb") as f:
            while chunk := r.read(1 << 18):
                done += len(chunk)
                if done > up.size:
                    break
                h.update(chunk)
                f.write(chunk)
                pct = done * 100 // up.size
                if pct != last:
                    last = pct
                    progress(pct)
        if done != up.size or h.hexdigest() != up.sha256:
            raise UpdateError("il file scaricato non corrisponde a quello pubblicato: non lo installo")
        part.replace(out)
        return out
    except OSError as exc:
        raise UpdateError("scaricamento interrotto: riprova") from exc
    finally:
        part.unlink(missing_ok=True)


def clean(folder: Path) -> None:
    """Remove the installers left by earlier updates (only files this module creates)."""
    if folder.is_dir():
        for p in folder.iterdir():
            if _SETUP_NAME.fullmatch(p.name.removesuffix(".part")):
                try:
                    p.unlink()
                except OSError:
                    pass                                     # still running: next time


def can_install() -> bool:
    return sys.platform == "win32" and getattr(sys, "frozen", False)


def launch_installer(setup: Path) -> None:
    """Start the installer; it closes what is left of the app, updates it and opens it again."""
    subprocess.Popen([str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/UPDATE=1"], close_fds=True)
