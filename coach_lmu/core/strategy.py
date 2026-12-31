"""Endurance plan: stints, stops, drivers, and whether lift and coast is worth it. Pure (ADR-0026)."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, fields, replace


@dataclass(frozen=True)
class Race:
    """What the driver fills in. The defaults are examples, not data of the game."""
    hours: float = 6.0
    lap_s: float = 120.0
    fuel_l: float = 3.0                # per lap
    energy_pct: float = 0.0            # per lap; 0: the car does not use virtual energy
    tank_l: float = 100.0
    stop_s: float = 60.0               # lost by stopping, without the time to refuel
    refuel_s: float = 40.0             # to go from empty to full
    tyre_s: float = 0.0                # more than a stop for fuel only, when the tyres are changed too
    tyre_every: float = 2.0            # new tyres at every so many stops; 0: never
    reserve_laps: float = 1.0          # left on board at every stop
    wet_pct: float = 10.0              # slower lap in the rain
    rain_from: float = 0.0             # the lap on which it is expected, to the end; 0: not
    lico_save_pct: float = 10.0
    lico_cost_s: float = 0.5
    drivers: str = "Pilota 1\nPilota 2\nPilota 3"
    double: bool = False               # two stints in a row for each driver
    start: str = ""                    # "14:00"
    each: tuple = ()                   # (driver, fuel per lap, energy per lap, lap time); 0: like the values above

    @staticmethod
    def load(data: dict) -> "Race":
        """What was saved; a value that makes no sense becomes the default one."""
        base, ok = Race(), {}
        for f in fields(Race):
            if f.name == "each":
                ok["each"] = _each(data.get("each"))
                continue
            try:
                value = type(getattr(base, f.name))(data[f.name])
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            low = 0.01 if f.name in ("hours", "lap_s", "fuel_l", "tank_l") else 0.0
            if not isinstance(value, float) or (math.isfinite(value) and low <= value <= 1000.0):
                ok[f.name] = value
        return replace(base, **ok)

    def as_dict(self) -> dict:
        return asdict(self)

    def of(self, name: str | None) -> "Race":
        """The same race with the numbers of that driver, for everyone."""
        fuel, energy, lap = next((v for n, *v in self.each if n == name), (0.0, 0.0, 0.0))
        return replace(self, fuel_l=fuel or self.fuel_l, energy_pct=energy or self.energy_pct, lap_s=lap or self.lap_s, each=())

    def drive_s(self, first: int, laps: int) -> float:
        rainy = max(0, first + laps - max(first, round(self.rain_from))) if self.rain_from >= 1 else 0
        return laps * self.lap_s + rainy * self.lap_s * self.wet_pct / 100

    def laps_in(self, seconds: float) -> int:
        """Finished in that time, from the start."""
        dry = round(self.rain_from) - 1 if self.rain_from >= 1 else 0
        if self.rain_from < 1 or seconds <= dry * self.lap_s:
            return math.floor(seconds / self.lap_s)
        return dry + math.floor((seconds - dry * self.lap_s) / (self.lap_s * (1 + self.wet_pct / 100)))

    def swap_stop(self, lengths: list[int]) -> int | None:
        """The first stop, from 1, at which the rain has come (or comes at once): there the wets can go on."""
        end = 0
        for i, k in enumerate(lengths[:-1], 1):
            end += k
            if self.rain_from >= 1 and end >= round(self.rain_from) - 1:
                return i
        return None

    @property
    def share(self) -> float:
        """The part of a full load that a lap takes: fuel or energy, whichever ends first."""
        return max(self.fuel_l / self.tank_l, self.energy_pct / 100)

    def new_tyres(self, stop: int) -> bool:
        """``stop`` counts from 1."""
        every = round(self.tyre_every)
        return every > 0 and stop % every == 0

    def standing(self, stop: int) -> float:
        """Lost at that stop, without the time to refuel."""
        return self.stop_s + (self.tyre_s if self.new_tyres(stop) else 0.0)

    @property
    def energy_limits(self) -> bool:
        return self.energy_pct / 100 > self.fuel_l / self.tank_l

    @property
    def stint_laps(self) -> int:
        return max(0, math.floor(1 / self.share - self.reserve_laps + 1e-9)) if self.share > 0 else 0


def _each(data) -> tuple:
    out = []
    for row in data if isinstance(data, (list, tuple)) else ():
        try:
            name, values = str(row[0]), [float(v) for v in row[1:4]]
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if name and len(values) == 3 and all(math.isfinite(v) and 0 <= v <= 1000 for v in values) and any(values):
            out.append((name, *values))
    return tuple(out)


@dataclass(frozen=True)
class Driver:
    name: str
    hours: tuple[tuple[float, float], ...] = ()              # free in these hours of the race; empty: always

    def free(self, a: float, b: float) -> bool:
        return not self.hours or any(x <= a / 3600 + 1e-6 and b / 3600 <= y + 1e-6 for x, y in self.hours)


@dataclass(frozen=True)
class Stint:
    laps: int
    first: int                         # lap number, from 1
    begin: float                       # race seconds
    end: float
    driver: str | None                 # None: nobody is free
    add: float                         # share taken on at the stop before it
    tyres: bool                        # new ones at the stop before it
    window: tuple[int, int] | None     # laps between which the stop after it can be made without adding one
    wet: bool = False                  # at that stop the rain has come: wets, if the track asks for them


@dataclass(frozen=True)
class Plan:
    laps: int
    stints: list[Stint]
    time_s: float

    @property
    def stops(self) -> int:
        return len(self.stints) - 1

    def driven(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for s in self.stints:
            if s.driver:
                out[s.driver] = out.get(s.driver, 0.0) + s.end - s.begin
        return out


_HOURS = re.compile(r"(\d+(?:[.,]\d+)?)\s*-\s*(\d+(?:[.,]\d+)?)")


def parse_drivers(text: str) -> list[Driver]:
    """One per line: "Anna", or "Anna 0-3, 5-6" when free only in those hours of the race."""
    out = []
    for line in text.splitlines():
        spans = _HOURS.findall(line)
        name = _HOURS.split(line)[0].strip(" ,:;(") if spans else line.strip()
        if name:
            num = lambda s: float(s.replace(",", "."))
            out.append(Driver(name, tuple((num(a), num(b)) for a, b in spans if num(b) > num(a))))
    return out


def _lengths(laps: int, stops: int, most: int) -> list[int]:
    """Full stints first: whatever happens later, the short one leaves room."""
    out = []
    for after in range(stops, -1, -1):
        out.append(min(most, max(1, laps - after)))          # a stint of no laps is not a stint
        laps -= out[-1]
    return out


def _fills(lengths: list[int], share: float, reserve: float) -> list[float]:
    """What is taken on at every stop: only what the next stint needs."""
    left, out = 1.0, []
    for done, coming in zip(lengths, lengths[1:]):
        left -= done * share
        add = max(0.0, min(1.0, (coming + reserve) * share) - left)
        left += add
        out.append(add)
    return out


def _standing(r: Race, lengths: list[int]) -> list[float]:
    swap = r.swap_stop(lengths)
    return [r.stop_s + (r.tyre_s if r.new_tyres(i) or i == swap else 0.0) for i in range(1, len(lengths))]


def _stop_time(r: Race, laps: int, stops: int, most: int, share: float) -> float:
    lengths = _lengths(laps, stops, most)
    return sum(_standing(r, lengths)) + r.refuel_s * sum(_fills(lengths, share, r.reserve_laps))


def _distance(r: Race, stops: int, most: int, share: float, extra_s: float = 0.0) -> int:
    """Laps done with that many stops, whether or not the load is enough. The lap under way at the end is finished."""
    total, laps = r.hours * 3600 - extra_s, 0
    new = r.laps_in(total) + 1
    for _ in range(20):                                      # the stops take time, so there are fewer laps, so ...
        if new == laps:
            break
        laps = new
        lost = _stop_time(r, min(laps, (stops + 1) * most), stops, most, share)
        new = max(1, r.laps_in(total - lost) + 1)
    return min(laps, new)


def _pick(free: list[Driver], out: list[str | None], done: dict[str, float], double: bool) -> str | None:
    """Who drives after ``out``, of those who are free."""
    last = out[-1] if out else None
    again = double and last and (len(out) < 2 or out[-2] != last)
    if again and any(d.name == last for d in free):
        return last
    rested = [d for d in free if d.name != last] or free
    return min(rested, key=lambda d: done[d.name]).name if rested else None


def _assign(spans: list[tuple[float, float]], drivers: list[Driver], double: bool) -> list[str | None]:
    out: list[str | None] = []
    done = {d.name: 0.0 for d in drivers}
    for a, b in spans:
        pick = _pick([d for d in drivers if d.free(a, b)], out, done, double)
        if pick:
            done[pick] += b - a
        out.append(pick)
    return out


def _to_the_end(q: Race, first: int, seconds: float, most: int) -> int:
    """Laps of a stint that begins that long before the end: the lap under way is finished."""
    k = 1
    while k <= most and q.drive_s(first, k) <= seconds:
        k += 1
    return k


def _plan_people(r: Race) -> Plan | None:
    """Every stint as long as its own driver can make it."""
    drivers, total = parse_drivers(r.drivers), r.hours * 3600
    who: list[str | None] = []
    done = {d.name: 0.0 for d in drivers}
    parts: list[tuple[Race, int, float, float, bool]] = []    # driver's numbers, laps, begin, end, wets
    t, lap, left, swapped = 0.0, 1, 1.0, False
    adds: list[float] = []
    while len(parts) < 500:
        i = len(parts)
        free = [d for d in drivers if d.free(t, min(total, t + r.of(d.name).drive_s(lap, max(1, r.of(d.name).stint_laps))))]
        name = _pick(free, who, done, r.double)
        q = r.of(name)
        most = q.stint_laps
        if most < 1 or q.lap_s <= 0:
            return None
        wet = False
        if i:
            wet = not swapped and r.rain_from >= 1 and lap - 1 >= round(r.rain_from) - 1
            swapped = swapped or wet
            t += r.stop_s + (r.tyre_s if r.new_tyres(i) or wet else 0.0)
            for _ in range(3):                               # taking on fuel leaves less time to drive
                k = min(most, _to_the_end(q, lap, total - t - r.refuel_s * max(0.0, (most + r.reserve_laps) * q.share - left), most))
                add = max(0.0, min(1.0, (k + r.reserve_laps) * q.share) - left)
                k = min(most, _to_the_end(q, lap, total - t - r.refuel_s * add, most))
                add = max(0.0, min(1.0, (k + r.reserve_laps) * q.share) - left)
            t += r.refuel_s * add
            adds.append(add)
            left += add
        k = min(most, _to_the_end(q, lap, total - t, most))
        end = t + q.drive_s(lap, k)
        parts.append((q, k, t, end, wet))
        who.append(name)
        if name:
            done[name] += end - t
        t, lap, left = end, lap + k, left - k * q.share
        if t > total:
            break
    else:
        return None
    laps, room, n = lap - 1, [q.stint_laps for q, *_ in parts], len(parts) - 1
    stints, first = [], 1
    for i, (q, k, a, b, wet) in enumerate(parts):
        window = (max(1, laps - sum(room[i + 1:])), sum(room[:i + 1])) if i < n else None
        stints.append(Stint(k, first, a, b, who[i], adds[i - 1] if i else 0.0, i > 0 and (r.new_tyres(i) or wet), window, wet))
        first += k
    return Plan(laps, stints, t)


def team_average(r: Race, p: Plan) -> Race:
    """One set of numbers for the whole race, weighted by the laps each driver does."""
    if not r.each:
        return r
    q = [(r.of(s.driver), s.laps / p.laps) for s in p.stints]
    mean = lambda name: sum(getattr(x, name) * w for x, w in q)
    return replace(r, fuel_l=mean("fuel_l"), energy_pct=mean("energy_pct"), lap_s=mean("lap_s"), each=())


def plan(r: Race, stops: int | None = None) -> Plan | None:
    """The fewest stops that finish the race. None: the load does not last a lap plus the reserve."""
    if r.each and r.hours > 0:
        return _plan_people(r)
    most = r.stint_laps
    if most < 1 or r.lap_s <= 0 or r.hours <= 0:
        return None
    for n in range(0, 500):
        laps = max(n + 1, _distance(r, n, most, r.share))
        if laps <= (n + 1) * most:
            break
    else:
        return None
    lengths = _lengths(laps, n, most)
    fills = _fills(lengths, r.share, r.reserve_laps)
    spans, t, lap, standing, swap = [], 0.0, 1, _standing(r, lengths), r.swap_stop(lengths)
    for i, k in enumerate(lengths):
        if i:
            t += standing[i - 1] + r.refuel_s * fills[i - 1]
        spans.append((t, t + r.drive_s(lap, k)))
        t, lap = spans[-1][1], lap + k
    who = _assign(spans, parse_drivers(r.drivers), r.double)
    stints, first = [], 1
    for i, (k, (a, b)) in enumerate(zip(lengths, spans)):
        window = (max(1, laps - (n - i) * most), (i + 1) * most) if i < n else None
        stints.append(Stint(k, first, a, b, who[i], fills[i - 1] if i else 0.0, i > 0 and (r.new_tyres(i) or i == swap), window,
                            swap is not None and i == swap))
        first += k
    return Plan(laps, stints, t)


@dataclass(frozen=True)
class LicoAdvice:
    kind: str                          # "yes" | "costs" | "too_far" | "no_stops"
    stops: int = 0                     # without it
    need: float = 0.0                  # average saving needed over the race, as a share
    laps_with: int = 0                 # laps with lift and coast at the driver's own saving
    laps: int = 0
    gain_s: float = 0.0                # over the whole race
    break_even_s: float = 0.0          # worth it while a lap with it costs less than this
    fuel_l: float = 0.0                # target per lap
    energy_pct: float = 0.0


def lico(r: Race, base: Plan, margin_s: float) -> LicoAdvice:
    """Saving is worth something only when it takes away a stop."""
    n = base.stops
    if n == 0:
        return LicoAdvice("no_stops")
    laps = _distance(r, n - 1, r.stint_laps, r.share)        # one stop less leaves time for more laps
    stint = math.ceil(laps / n)
    target = 1 / (stint + r.reserve_laps)
    need = max(0.0, 1 - target / r.share)
    save = r.lico_save_pct / 100
    with_it = math.ceil(laps * need / save - 1e-9) if save > 0 else laps + 1
    saved = _stop_time(r, base.laps, n, r.stint_laps, r.share) - _stop_time(r, laps, n - 1, stint, target)
    gain = saved - with_it * r.lico_cost_s
    kind = "too_far" if with_it > laps else "yes" if gain >= margin_s else "costs"
    return LicoAdvice(kind, n, need, with_it, laps, gain, saved / with_it if with_it else 0.0, r.fuel_l * (1 - need), r.energy_pct * (1 - need))


def with_lico(r: Race, a: LicoAdvice) -> Plan | None:
    """The plan that the advice describes; only when it says yes and the stops really go down."""
    if a.kind != "yes":
        return None
    p = plan(replace(r, fuel_l=a.fuel_l, energy_pct=a.energy_pct))
    return p if p is not None and (p.stops, p.laps) == (a.stops - 1, a.laps) else None


def in_the_wet(r: Race) -> Race:
    """Slower laps, the same consumption per lap: on the safe side, in the wet a lap takes less."""
    k = 1 + r.wet_pct / 100
    return replace(r, lap_s=r.lap_s * k, rain_from=0.0, each=tuple((n, f, e, s * k) for n, f, e, s in r.each))


@dataclass(frozen=True)
class RainPlan:
    """What the driver can do about the rain expected from a lap on."""
    stop: int | None                   # the first planned stop with rain; None: no stop left
    lap: int                           # its lap, or the last of the race
    slicks: int                        # laps in the rain until then
    move: tuple[int, int] | None       # (stop, lap): a planned stop can wait or come forward to the rain, none added
    cost_s: float                      # of a stop made for the tyres only
    even_s: float                      # what the wets must gain a lap for that stop to pay


def rain_plan(r: Race, p: Plan, tyre_s: float) -> RainPlan | None:
    """``tyre_s``: what a tyre change takes while the plan does not know."""
    x = round(r.rain_from)
    if r.rain_from < 1 or x > p.laps:
        return None
    ends = [s.first + s.laps - 1 for s in p.stints[:-1]]
    i = r.swap_stop([s.laps for s in p.stints])
    lap = ends[i - 1] if i else p.laps
    slicks = max(0, lap - x + 1)
    move = next(((k, x - 1) for k, s in enumerate(p.stints[:-1], 1) if slicks and s.window[0] <= x - 1 <= s.window[1]), None)
    cost = r.stop_s + (r.tyre_s or tyre_s)
    return RainPlan(i, lap, slicks, move, cost, cost / slicks if slicks else 0.0)
