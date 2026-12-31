"""Which tyres were really on the car (ADR-0038). Pure.

The game publishes an optimal temperature that belongs to the compound. Recordings made before 0.21.0 only hold the
name read at the start of the session, which can be the one of tyres taken off a moment later.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator

from coach_lmu.sources.base import CarState, Compound, Event, SessionInfo, WHEEL_FIELDS

_OPTIMAL = WHEEL_FIELDS.index("optimal")


def observe(events: Iterable[Event], votes: Counter) -> None:
    """Add a vote (car, name, optimal) for each name that kept one optimal temperature through the whole recording."""
    seen: dict[tuple[str, str], set[int]] = {}
    car = name = ""
    for e in events:
        if isinstance(e, SessionInfo):
            car, name = e.vehicle_model or e.vehicle_name, e.front_compound
        elif isinstance(e, Compound):
            name = e.front
        elif isinstance(e, CarState) and name and e.wheels[_OPTIMAL] > 0:
            seen.setdefault((car, name), set()).add(round(e.wheels[_OPTIMAL]))
    for (car, name), values in seen.items():
        if len(values) == 1:
            votes[car, name, values.pop()] += 1


def elected(votes: Counter) -> dict[tuple[str, str], int]:
    out: dict[tuple[str, str], int] = {}
    for (car, name, value), _ in sorted(votes.items(), key=lambda v: (-v[1], v[0])):
        out.setdefault((car, name), value)
    return out


def corrected(events: Iterable[Event], known: dict[tuple[str, str], int]) -> Iterator[Event]:
    """The same events, with a Compound added where the tyres on the car cannot be the ones named.

    Only when both are known: the name in force has another optimal temperature, and just one name has this one.
    """
    car = name = ""
    for e in events:
        if isinstance(e, SessionInfo):
            car, name = e.vehicle_model or e.vehicle_name, e.front_compound
        elif isinstance(e, Compound):
            name = e.front
        elif isinstance(e, CarState) and known:
            value = round(e.wheels[_OPTIMAL])
            if known.get((car, name), value) != value:
                right = [n for (c, n), v in known.items() if c == car and v == value]
                if len(right) == 1:
                    name = right[0]
                    yield Compound(name, name)
        yield e
