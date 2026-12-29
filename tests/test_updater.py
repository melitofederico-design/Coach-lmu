"""ADR-0014: updates from GitHub releases. No test touches the network."""

from __future__ import annotations

import hashlib
import io
import urllib.error

import pytest

from coach_lmu import updater
from coach_lmu.updater import DOWNLOAD_PREFIX, UpdateError

BODY = b"installer" * 1000


def _release(version="9.1.0", **asset):
    name = f"CoachLMU-Setup-{version}.exe"
    return {"tag_name": f"v{version}", "body": "- Novità", "assets": [{
        "name": name, "size": len(BODY), "digest": "sha256:" + hashlib.sha256(BODY).hexdigest(),
        "browser_download_url": f"{DOWNLOAD_PREFIX}v{version}/{name}", **asset}]}


def _serve(data):
    return lambda url, timeout: io.BytesIO(data)


def test_only_newer_releases_are_offered():
    assert updater.parse_release(_release("0.10.0"), "0.9.1").version == "0.10.0"      # numbers, not text
    assert updater.parse_release(_release("0.5.0"), "0.5.0") is None
    assert updater.parse_release(_release("0.4.0"), "0.5.0") is None
    assert updater.parse_release({**_release(), "prerelease": True}, "0.5.0") is None


@pytest.mark.parametrize("asset", [
    {"digest": None}, {"digest": "md5:abc"}, {"size": 0}, {"size": 10**12}, {"name": "other.exe"},
    {"name": "..\\CoachLMU-Setup-9.1.0.exe"}, {"browser_download_url": "https://example.com/CoachLMU-Setup-9.1.0.exe"},
])
def test_anything_unverifiable_is_refused(asset):
    with pytest.raises(UpdateError):
        updater.parse_release(_release(**asset), "0.5.0")


def test_check_reports_no_release_and_no_network():
    def fail(exc):
        def opener(url, timeout):
            raise exc
        return opener
    assert updater.check(opener=fail(urllib.error.HTTPError("u", 404, "", None, None))) is None
    with pytest.raises(UpdateError):
        updater.check(opener=fail(urllib.error.URLError("offline")))
    with pytest.raises(UpdateError):
        updater.check(opener=_serve(b"<html>"))


def test_download_verifies_and_cleans_up(tmp_path):
    up = updater.parse_release(_release(), "0.5.0")
    (tmp_path / "CoachLMU-Setup-0.4.0.exe").write_bytes(b"old")
    (tmp_path / "keep.txt").write_text("mine")
    seen = []
    out = updater.download(up, tmp_path, seen.append, _serve(BODY))
    assert out.read_bytes() == BODY and seen[-1] == 100
    assert sorted(p.name for p in tmp_path.iterdir()) == [up.name, "keep.txt"]
    for bad in (BODY[:-1] + b"X", BODY[:-5], BODY + b"more"):
        with pytest.raises(UpdateError):
            updater.download(up, tmp_path, opener=_serve(bad))
        assert [p.name for p in tmp_path.iterdir()] == ["keep.txt"]
