"""Was the track the same? Grip, temperature and water of each lap (ADR-0020). Pure.

Two setups can only be compared on laps driven on a similar track. A lap carries ``meta["track"]``; a value the
recording does not have is None and never counts as a difference, but the comparison is then marked as unsure.
"""

from __future__ import annotations

from collections import Counter

import numpy as np

FIELDS = ("grip", "temp", "air", "wet", "rain")


def of(lap) -> dict:
    return lap.meta.get("track") or {}


def typical(laps: list) -> dict:
    """The usual value of each field over the laps; the most frequent level for the grip, which is not a scale."""
    out = {}
    for k in FIELDS:
        v = [t[k] for t in map(of, laps) if t.get(k) is not None]
        if v:
            out[k] = Counter(sorted(v)).most_common(1)[0][0] if k == "grip" else float(np.median(v))
    return out


def differs(a: dict, b: dict, cfg: dict) -> list[str]:
    """The fields that changed too much to compare lap times or the behaviour of the car."""
    limit = {"grip": 0, "temp": cfg["max_track_temp_difference"], "wet": cfg["max_wetness_difference"],
             "rain": cfg["max_rain_difference"]}
    return [k for k, most in limit.items() if a.get(k) is not None and b.get(k) is not None and abs(a[k] - b[k]) > most]


def alike(laps: list, ref: dict, cfg: dict) -> list:
    return [t for t in laps if not differs(of(t), ref, cfg)]


def matched(before: list, after: list, cfg: dict) -> tuple[list, list]:
    """The laps of both groups driven on a track like the usual one of ``after``."""
    ref = typical(after)
    return alike(before, ref, cfg), alike(after, ref, cfg)


def known(laps: list) -> bool:
    return all(of(t).get("grip") is not None and of(t).get("temp") is not None for t in laps)
