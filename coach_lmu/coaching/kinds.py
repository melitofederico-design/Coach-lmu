"""Advice kinds, in the order the coach corrects them (brief §4: braking, then Vmin, then exit)."""

from __future__ import annotations

import enum


class AdviceKind(enum.Enum):
    BRAKE_CONSISTENCY = "brake_consistency"
    BRAKE_LATER = "brake_later"
    BRAKE_EARLIER = "brake_earlier"
    BRAKE_PRESSURE = "brake_pressure"
    VMIN = "vmin"
    THROTTLE_ON = "throttle_on"
    FULL_THROTTLE = "full_throttle"

    @property
    def unit(self) -> str:
        return {"vmin": "km/h", "brake_pressure": "%"}.get(self.value, "m")
