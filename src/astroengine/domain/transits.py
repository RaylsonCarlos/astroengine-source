"""Transits to a natal chart: snapshot and period search (ADR-0034, ADR-0035)."""

from __future__ import annotations

import bisect
import math
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain.aspects import (
    Aspect,
    AspectConfig,
    AspectPoint,
    AspectType,
    find_cross_aspects,
)
from astroengine.domain.chart import (
    BODY_POINTS,
    OPTIONAL_BODIES,
    Chart,
    ChartPoint,
    ChartWarning,
    aspect_point,
    aspect_points,
    body_of,
    calc_options,
    calc_points,
)
from astroengine.domain.errors import RangeTooLargeError
from astroengine.domain.zodiac import (
    SIGN_WIDTH,
    Sign,
    ZodiacPosition,
    house_of,
    normalize,
    signed_delta,
    zodiac_position,
)
from astroengine.engine import GeoPoint

TRANSIT_ORB = 1.0  # default orb of every aspect type (ADR-0035)
DEFAULT_SEARCH_POINTS: tuple[ChartPoint, ...] = tuple(
    p for p in BODY_POINTS if p not in (ChartPoint.MOON, ChartPoint.LILITH)
)
MAX_SEARCH_DAYS = 3660.0
MAX_SEARCH_DAYS_WITH_MOON = 400.0
MAX_EVENTS = 10_000
_STEP_DAYS = {ChartPoint.MOON: 0.25}  # others: 1 day
_DEFAULT_STEP = 1.0
_PRECISION = 1.0 / 86400.0  # bisection stops at one second
_SIGNS = tuple(Sign)


@dataclass(frozen=True, slots=True)
class TransitBody:
    point: ChartPoint
    position: ZodiacPosition
    latitude: float
    distance_au: float
    speed_longitude: float
    retrograde: bool
    natal_house: int


@dataclass(frozen=True, slots=True)
class Transits:
    jd_ut: float
    bodies: tuple[TransitBody, ...]
    aspects: tuple[Aspect, ...]  # first = transiting point, second = natal point
    warnings: tuple[ChartWarning, ...]


def calc_transits(natal: Chart, jd_ut: float, place: GeoPoint, config: AspectConfig) -> Transits:
    """Transiting bodies at ``jd_ut`` (observer at ``place``) and their aspects to ``natal``."""
    settings = natal.settings
    positions, warnings = calc_points(jd_ut, BODY_POINTS, calc_options(settings, place), settings)
    cusps = tuple(c.longitude for c in natal.houses.cusps)
    bodies: list[TransitBody] = []
    moving: list[AspectPoint] = []
    for point, pos in positions:
        entries = [(point, pos.longitude, pos.latitude)]
        if point is ChartPoint.NORTH_NODE:
            entries.append((ChartPoint.SOUTH_NODE, pos.longitude + 180.0, -pos.latitude))
        for name, lon, lat in entries:
            bodies.append(
                TransitBody(
                    point=name,
                    position=zodiac_position(lon),
                    latitude=lat,
                    distance_au=pos.distance_au,
                    speed_longitude=pos.speed_longitude,
                    retrograde=pos.retrograde,
                    natal_house=house_of(lon, cusps),
                )
            )
        moving.append(aspect_point(point, pos.longitude, pos.speed_longitude))
    aspects = find_cross_aspects(moving, aspect_points(natal, fixed=True), config)
    return Transits(jd_ut, tuple(bodies), aspects, warnings)


# --- period search -------------------------------------------------------------------------


class EventKind(StrEnum):
    ASPECT = "aspect"
    STATION = "station"
    INGRESS = "ingress"


class Station(StrEnum):
    RETROGRADE = "retrograde"  # turns retrograde
    DIRECT = "direct"  # turns direct


@dataclass(frozen=True, slots=True)
class TransitEvent:
    kind: EventKind
    jd_ut: float
    body: ChartPoint
    longitude: float
    retrograde: bool
    natal_point: ChartPoint | None = None  # aspect
    aspect: AspectType | None = None  # aspect
    station: Station | None = None  # station
    sign: Sign | None = None  # ingress: the sign entered


@dataclass(frozen=True, slots=True)
class _Targets:
    """Longitudes to watch, sorted, with what reaching each one means."""

    longitudes: list[float]
    labels: list[tuple[ChartPoint, AspectType] | int]  # (natal point, aspect) or sign boundary

    @classmethod
    def build(cls, items: list[tuple[float, tuple[ChartPoint, AspectType] | int]]) -> _Targets:
        items.sort(key=lambda item: item[0])
        return cls([lon for lon, _ in items], [label for _, label in items])

    def crossed(self, start: float, arc: float) -> list[int]:
        """Indices of targets passed when moving ``arc`` degrees from ``start``.

        Forward motion covers (start, start + arc]; backward motion covers [start + arc, start).
        Consecutive steps therefore never count a target twice.
        """
        lons = self.longitudes
        if arc > 0:
            lo, hi = start, start + arc
            if hi < 360.0:
                return list(range(bisect.bisect_right(lons, lo), bisect.bisect_right(lons, hi)))
            return list(range(bisect.bisect_right(lons, lo), len(lons))) + list(
                range(0, bisect.bisect_right(lons, hi - 360.0))
            )
        if arc < 0:
            lo, hi = start + arc, start
            if lo >= 0.0:
                return list(range(bisect.bisect_left(lons, lo), bisect.bisect_left(lons, hi)))
            return list(range(bisect.bisect_left(lons, lo + 360.0), len(lons))) + list(
                range(0, bisect.bisect_left(lons, hi))
            )
        return []


class _Sampler:
    """Longitude and speed of one body, one engine call (and lock) per sample (ADR-0035)."""

    def __init__(self, point: ChartPoint, options: engine.CalcOptions, chart: Chart) -> None:
        self.body = body_of(point, chart.settings)
        self.options = options
        self.warnings: dict[str, ChartWarning] = {}
        self._last: tuple[float, tuple[float, float]] | None = None

    def __call__(self, jd_ut: float) -> tuple[float, float] | None:
        if self._last is not None and self._last[0] == jd_ut:
            return self._last[1]
        try:
            lon, speed, mode = engine.calc_longitude(jd_ut, self.body, self.options)
        except engine.BodyUnavailableError as exc:
            if self.body not in OPTIONAL_BODIES:
                raise
            self.warnings.setdefault(
                "body_unavailable",
                ChartWarning(
                    "body_unavailable",
                    f"{self.body.value} could not be computed and was left out: {exc.reason}",
                ),
            )
            return None
        if mode is engine.EphemerisMode.MOSHIER:
            self.warnings.setdefault(
                "moshier_fallback",
                ChartWarning(
                    "moshier_fallback",
                    "Swiss Ephemeris data files unavailable for part of the period; used the "
                    "lower-precision Moshier ephemeris.",
                ),
            )
        self._last = (jd_ut, (lon, speed))
        return lon, speed


def solve_root(
    f: Callable[[float], tuple[float, float]],
    ta: float,
    tb: float,
    fa: float,
    fb: float,
) -> float:
    """Time in [ta, tb] where ``f`` changes sign, to ``_PRECISION``.

    ``f(t)`` returns the value and its time derivative. Newton steps from the linear
    interpolation, falling back to bisection whenever a step leaves the bracket.
    """
    t = ta if fa == fb else ta + (tb - ta) * fa / (fa - fb)
    for _ in range(60):
        value, slope = f(t)
        if value == 0.0:
            return t
        if (value > 0.0) == (fa > 0.0):
            ta, fa = t, value
        else:
            tb = t
        step = value / slope if slope else math.inf
        nxt = t - step
        if not ta < nxt < tb:
            nxt = (ta + tb) / 2.0
        elif abs(step) < _PRECISION:
            return t  # within a second of the root; already sampled, so reused by the caller
        if tb - ta < _PRECISION:
            return (ta + tb) / 2.0
        t = nxt
    return t


def check_search_range(start_jd: float, end_jd: float, points: tuple[ChartPoint, ...]) -> None:
    """Raise ``RangeTooLargeError`` for a period over the ADR-0035 bound."""
    limit = MAX_SEARCH_DAYS_WITH_MOON if ChartPoint.MOON in points else MAX_SEARCH_DAYS
    if end_jd - start_jd > limit:
        raise RangeTooLargeError(
            f"the search period is {end_jd - start_jd:.0f} days; at most {limit:.0f} days "
            + ("when the Moon is included" if ChartPoint.MOON in points else "are allowed")
        )


def search_transits(
    natal: Chart,
    start_jd: float,
    end_jd: float,
    place: GeoPoint,
    points: tuple[ChartPoint, ...],
    aspects: tuple[AspectType, ...],
    kinds: frozenset[EventKind],
) -> tuple[tuple[TransitEvent, ...], tuple[ChartWarning, ...]]:
    """Exact transit events in [start_jd, end_jd], in time order (ADR-0035)."""
    check_search_range(start_jd, end_jd, points)
    if end_jd <= start_jd:
        raise ValueError("end must be after start")
    options = calc_options(natal.settings, place)
    aspect_targets: list[tuple[float, tuple[ChartPoint, AspectType] | int]] = []
    if EventKind.ASPECT in kinds:
        for p in aspect_points(natal):
            for kind in aspects:
                offsets = (kind.angle,) if kind.angle in (0.0, 180.0) else (kind.angle, -kind.angle)
                for offset in offsets:
                    aspect_targets.append(
                        (normalize(p.longitude + offset), (ChartPoint(p.name), kind))
                    )
    targets = _Targets.build(aspect_targets)
    signs = _Targets.build([(i * SIGN_WIDTH, i) for i in range(12)])

    events: list[TransitEvent] = []
    warnings: dict[str, ChartWarning] = {}
    for point in points:
        sampler = _Sampler(point, options, natal)
        _search_body(point, sampler, start_jd, end_jd, targets, signs, kinds, events)
        for code, w in sampler.warnings.items():
            warnings.setdefault(code, w)
    events.sort(key=lambda e: e.jd_ut)
    return tuple(events), tuple(warnings.values())


def _search_body(
    point: ChartPoint,
    sample: _Sampler,
    start_jd: float,
    end_jd: float,
    targets: _Targets,
    signs: _Targets,
    kinds: frozenset[EventKind],
    events: list[TransitEvent],
) -> None:
    """Append ``point``'s events to ``events``; a body that cannot be computed is skipped."""
    first = sample(start_jd)
    if first is None:
        return
    step = _STEP_DAYS.get(point, _DEFAULT_STEP)
    count = max(1, math.ceil((end_jd - start_jd) / step))

    def at(t: float) -> tuple[float, float]:
        value = sample(t)
        if value is None:  # available at start_jd: only Chiron's range can end mid-search
            raise engine.BodyUnavailableError(sample.body, "outside its ephemeris range")
        return value

    def add(kind: EventKind, t: float, **extra: object) -> None:
        lon, speed = at(t)
        events.append(TransitEvent(kind, t, point, lon, speed < 0.0, **extra))  # type: ignore[arg-type]
        if len(events) > MAX_EVENTS:
            raise RangeTooLargeError(
                f"more than {MAX_EVENTS} events; use a shorter period or fewer bodies, "
                "aspects or event types"
            )

    a = _Sample(start_jd, *first)
    for i in range(1, count + 1):
        tb = min(start_jd + i * step, end_jd)
        b = _Sample(tb, *at(tb))
        arc = signed_delta(b.lon, a.lon)
        if EventKind.ASPECT in kinds:
            for index in targets.crossed(a.lon, arc):
                natal_point, aspect = targets.labels[index]  # type: ignore[misc]
                t = _solve_longitude(at, a, b, targets.longitudes[index])
                add(EventKind.ASPECT, t, natal_point=natal_point, aspect=aspect)
        if EventKind.INGRESS in kinds:
            for index in signs.crossed(a.lon, arc):
                t = _solve_longitude(at, a, b, signs.longitudes[index])
                entered = index if arc > 0 else (index - 1) % 12
                add(EventKind.INGRESS, t, sign=_SIGNS[entered])
        if EventKind.STATION in kinds and (a.speed > 0.0 >= b.speed or a.speed < 0.0 <= b.speed):
            t = solve_root(lambda t: _speed_slope(at, t), a.t, b.t, a.speed, b.speed)
            add(
                EventKind.STATION,
                t,
                station=Station.RETROGRADE if a.speed > 0.0 else Station.DIRECT,
            )
        a = b


@dataclass(frozen=True, slots=True)
class _Sample:
    t: float
    lon: float
    speed: float


def _solve_longitude(
    at: Callable[[float], tuple[float, float]], a: _Sample, b: _Sample, x: float
) -> float:
    """Time between samples ``a`` and ``b`` when the longitude reaches ``x``."""

    def f(t: float) -> tuple[float, float]:
        lon, speed = at(t)
        return signed_delta(lon, x), speed

    return solve_root(f, a.t, b.t, signed_delta(a.lon, x), signed_delta(b.lon, x))


def _speed_slope(at: Callable[[float], tuple[float, float]], t: float) -> tuple[float, float]:
    """Speed and its derivative (central difference of one minute)."""
    h = 1.0 / 1440.0
    return at(t)[1], (at(t + h)[1] - at(t - h)[1]) / (2 * h)
