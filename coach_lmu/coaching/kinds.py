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


FOCUS_AUTO = "auto"
# what the driver chose to work on -> the kinds of advice given live
FOCUS_KINDS: dict[str, tuple[AdviceKind, ...]] = {
    "braking": (AdviceKind.BRAKE_LATER, AdviceKind.BRAKE_EARLIER, AdviceKind.BRAKE_PRESSURE),
    "vmin": (AdviceKind.VMIN,),
    "exit": (AdviceKind.THROTTLE_ON, AdviceKind.FULL_THROTTLE),
    "consistency": (AdviceKind.BRAKE_CONSISTENCY,),
}
