"""When a long text or voice message may be delivered while driving (brief §4). Pure.

Never while braking or cornering: each corner is a quiet zone from
``message_gap_before_brake_m`` before the reference braking point to
``message_gap_after_exit_m`` after full throttle. Messages go in the gaps
(the straights), and only if they finish before the next quiet zone.
"""

from __future__ import annotations

from coach_lmu.core.metrics import CornerMetrics


def quiet_zones(ref_metrics: list[CornerMetrics], cfg: dict, exit_distance_m: float) -> list[tuple[float, float]]:
    zones = []
    for m in ref_metrics:
        if m.apex is None:
            continue
        start = (m.brake_point if m.brake_point is not None else m.apex - exit_distance_m) - cfg["message_gap_before_brake_m"]
        end_base = m.full_throttle or m.throttle_on or (m.apex + exit_distance_m)
        zones.append((start, end_base + cfg["message_gap_after_exit_m"]))
    zones.sort()
    merged: list[list[float]] = []
    for a, b in zones:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def message_windows(zones: list[tuple[float, float]], track_length: float) -> list[tuple[float, float]]:
    """Free stretches between quiet zones, on a closed track (a window may wrap past the line)."""
    if not zones:
        return [(0.0, track_length)]
    out = []
    for (a1, b1), (a2, _) in zip(zones, zones[1:]):
        if a2 > b1:
            out.append((b1, a2))
    last_end, first_start = zones[-1][1], zones[0][0] + track_length
    if first_start > last_end:
        out.append((last_end, first_start))          # end may exceed track_length: wraps
    return out


def can_deliver(d: float, length_m: float, windows: list[tuple[float, float]], track_length: float) -> bool:
    """True if a message starting at lap distance ``d`` and lasting ``length_m`` fits in one window."""
    for a, b in windows:
        for shift in (0.0, track_length):
            x = d + shift
            if a <= x and x + length_m <= b:
                return True
    return False
