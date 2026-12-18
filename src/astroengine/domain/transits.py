"""Transits to a natal chart: snapshot, period search and aspect windows (ADR-0034, ADR-0035,
ADR-0057)."""

from __future__ import annotations

import bisect
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import partial
from typing import Any

from astroengine import engine
from astroengine.domain.aspects import (
    Aspect,
    AspectConfig,
    AspectPoint,
    AspectType,
    DeclinationAspect,
    DeclinationPoint,
    DeclinationType,
    find_cross_aspects,
    find_cross_declination_aspects,
)
from astroengine.domain.chart import (
    BODY_POINTS,
    OPTIONAL_BODIES,
    Chart,
    ChartPoint,
    ChartWarning,
    StarResult,
    aspect_point,
    aspect_points,
    asteroid_rule,
    body_of,
    calc_options,
    calc_points,
    calc_star_positions,
    chart_body_points,
    declination_points,
    stars_touching,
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
    # ADR-0063, when requested: first = transiting body, second = natal body
    declination_aspects: tuple[DeclinationAspect, ...] = ()
    fixed_stars: tuple[StarResult, ...] = ()  # stars conjunct a transiting body


def calc_transits(natal: Chart, jd_ut: float, place: GeoPoint, config: AspectConfig) -> Transits:
    """Transiting bodies at ``jd_ut`` (observer at ``place``) and their aspects to ``natal``.

    The natal chart's settings say which asteroids, stars and declination aspects to add
    (ADR-0063).
    """
    settings = natal.settings
    options = calc_options(settings, place)
    positions, warnings = calc_points(jd_ut, chart_body_points(settings), options, settings)
    cusps = tuple(c.longitude for c in natal.houses.cusps)
    bodies: list[TransitBody] = []
    moving: list[AspectPoint] = []
    declinations: list[DeclinationPoint] = []
    for point, pos in positions:
        declinations.append(DeclinationPoint(point.value, pos.declination))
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
    aspects = asteroid_rule(find_cross_aspects(moving, aspect_points(natal, fixed=True), config))
    stars: tuple[StarResult, ...] = ()
    if settings.fixed_stars:
        found, star_warnings = calc_star_positions(jd_ut, options)
        lons = [(b.point, b.position.longitude) for b in bodies]
        stars, warnings = stars_touching(found, lons, settings.star_orb), warnings + star_warnings
    return Transits(
        jd_ut,
        tuple(bodies),
        aspects,
        warnings,
        declination_aspects=find_cross_declination_aspects(
            declinations,
            declination_points(natal),
            settings.declination_aspects,
            settings.declination_orb,
        ),
        fixed_stars=stars,
    )


# --- period search -------------------------------------------------------------------------


class EventKind(StrEnum):
    ASPECT = "aspect"
    STATION = "station"
    INGRESS = "ingress"
    # ADR-0063: opt-in, never among the default kinds
    STAR = "star"  # exact conjunction with one of the 22 stars of ADR-0060
    PARALLEL = "parallel"  # transiting declination equal to a natal body's
    CONTRAPARALLEL = "contraparallel"  # equal and opposite


DEFAULT_EVENT_KINDS: tuple[EventKind, ...] = (
    EventKind.ASPECT,
    EventKind.STATION,
    EventKind.INGRESS,
)
DECLINATION_EVENTS = {
    EventKind.PARALLEL: DeclinationType.PARALLEL,
    EventKind.CONTRAPARALLEL: DeclinationType.CONTRAPARALLEL,
}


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
    natal_point: ChartPoint | None = None  # aspect, parallel, contraparallel
    aspect: AspectType | None = None  # aspect
    station: Station | None = None  # station
    sign: Sign | None = None  # ingress: the sign entered
    star: engine.FixedStar | None = None  # star


@dataclass(frozen=True, slots=True)
class TransitWindow:
    """A maximal interval with ``body`` within orb of ``aspect`` to ``natal_point`` (ADR-0057).

    ``start``/``end`` are None when the body was already (still) in orb at the search start (end).
    """

    body: ChartPoint
    natal_point: ChartPoint
    aspect: AspectType
    start: float | None
    end: float | None
    exact: tuple[float, ...]  # exact hits inside the window, Julian Day UT
    retrograde_passes: bool  # some exact hit with the body retrograde


MIN_WINDOW_ORB = 0.1
MAX_WINDOW_ORB = 5.0


@dataclass(frozen=True, slots=True)
class _Zone:
    """Longitudes within ``orb`` of one exact aspect target."""

    natal_point: ChartPoint
    aspect: AspectType
    exact: float


@dataclass(frozen=True, slots=True)
class _Targets:
    """Longitudes to watch, sorted, with what reaching each one means."""

    longitudes: list[float]
    # (natal point, aspect), sign boundary, or (zone index, lower edge) for windows
    labels: list[Any]

    @classmethod
    def build(cls, items: list[tuple[float, Any]]) -> _Targets:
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
    """Longitude and speed of one body, one engine call (and lock) per sample (ADR-0035); with
    ``declination``, its declination and declination speed instead (ADR-0063)."""

    def __init__(
        self,
        point: ChartPoint,
        options: engine.CalcOptions,
        chart: Chart,
        *,
        declination: bool = False,
    ) -> None:
        self.body = body_of(point, chart.settings)
        self.options = options
        self.calc = engine.calc_declination if declination else engine.calc_longitude
        self.warnings: dict[str, ChartWarning] = {}
        self._last: tuple[float, tuple[float, float]] | None = None

    def __call__(self, jd_ut: float) -> tuple[float, float] | None:
        if self._last is not None and self._last[0] == jd_ut:
            return self._last[1]
        try:
            lon, speed, mode = self.calc(jd_ut, self.body, self.options)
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
    events, _, warnings = _search(natal, start_jd, end_jd, place, points, aspects, kinds, None)
    return events, warnings


def search_transit_windows(
    natal: Chart,
    start_jd: float,
    end_jd: float,
    place: GeoPoint,
    points: tuple[ChartPoint, ...],
    aspects: tuple[AspectType, ...],
    kinds: frozenset[EventKind],
    window_orb: float,
) -> tuple[tuple[TransitEvent, ...], tuple[TransitWindow, ...], tuple[ChartWarning, ...]]:
    """``search_transits`` plus the aspect windows of ADR-0057 (``kinds`` must include aspect)."""
    if EventKind.ASPECT not in kinds:
        raise ValueError("windows need aspect events")
    if not MIN_WINDOW_ORB <= window_orb <= MAX_WINDOW_ORB:
        raise ValueError("window orb out of range")
    return _search(natal, start_jd, end_jd, place, points, aspects, kinds, window_orb)


def _search(
    natal: Chart,
    start_jd: float,
    end_jd: float,
    place: GeoPoint,
    points: tuple[ChartPoint, ...],
    aspects: tuple[AspectType, ...],
    kinds: frozenset[EventKind],
    window_orb: float | None,
) -> tuple[tuple[TransitEvent, ...], tuple[TransitWindow, ...], tuple[ChartWarning, ...]]:
    check_search_range(start_jd, end_jd, points)
    if end_jd <= start_jd:
        raise ValueError("end must be after start")
    options = calc_options(natal.settings, place)
    aspect_targets: list[tuple[float, Any]] = []
    zones: list[_Zone] = []
    if EventKind.ASPECT in kinds:
        for p in aspect_points(natal):
            for kind in aspects:
                offsets = (kind.angle,) if kind.angle in (0.0, 180.0) else (kind.angle, -kind.angle)
                for offset in offsets:
                    exact = normalize(p.longitude + offset)
                    aspect_targets.append((exact, (ChartPoint(p.name), kind)))
                    zones.append(_Zone(ChartPoint(p.name), kind, exact))
    targets = _Targets.build(aspect_targets)
    signs = _Targets.build([(i * SIGN_WIDTH, i) for i in range(12)])
    edges: _Windows | None = None
    if window_orb is not None:
        edges = _Windows(zones, window_orb)
    warnings: dict[str, ChartWarning] = {}
    stars: _Stars | None = None
    if EventKind.STAR in kinds:
        stars, star_warnings = _Stars.build(start_jd, end_jd, options)
        for w in star_warnings:
            warnings.setdefault(w.code, w)
    levels = tuple(
        _Level(sign * p.declination, ChartPoint(p.name), kind)
        for kind, sign in ((EventKind.PARALLEL, 1.0), (EventKind.CONTRAPARALLEL, -1.0))
        if kind in kinds
        for p in declination_points(natal)
    )

    events: list[TransitEvent] = []
    windows: list[TransitWindow] = []
    for point in points:
        sampler = _Sampler(point, options, natal)
        tracker = None if edges is None else edges.tracker(point, windows, events)
        extra = _Extra(stars, levels, _Sampler(point, options, natal, declination=True))
        _search_body(
            point, sampler, start_jd, end_jd, targets, signs, kinds, events, tracker, extra
        )
        for code, w in (*sampler.warnings.items(), *extra.declination.warnings.items()):
            warnings.setdefault(code, w)
    events.sort(key=lambda e: e.jd_ut)
    order = {p: i for i, p in enumerate(points)}
    windows.sort(key=lambda w: (-math.inf if w.start is None else w.start, order[w.body]))
    return tuple(events), tuple(_with_exact(windows, events)), tuple(warnings.values())


def _with_exact(windows: list[TransitWindow], events: list[TransitEvent]) -> list[TransitWindow]:
    """Fill each window's exact hits from the aspect events (same body, point, aspect, in time)."""
    hits: dict[tuple[ChartPoint, ChartPoint | None, AspectType | None], list[TransitEvent]] = {}
    for e in events:
        if e.kind is EventKind.ASPECT:
            hits.setdefault((e.body, e.natal_point, e.aspect), []).append(e)
    out: list[TransitWindow] = []
    for w in windows:
        lo = -math.inf if w.start is None else w.start
        hi = math.inf if w.end is None else w.end
        inside = [e for e in hits.get((w.body, w.natal_point, w.aspect), []) if lo <= e.jd_ut <= hi]
        out.append(
            replace(
                w,
                exact=tuple(e.jd_ut for e in inside),
                retrograde_passes=any(e.retrograde for e in inside),
            )
        )
    return out


class _Windows:
    """Window edges (exact target ± orb) shared by every transiting body (ADR-0057)."""

    def __init__(self, zones: list[_Zone], orb: float) -> None:
        self.zones = zones
        self.orb = orb
        items: list[tuple[float, Any]] = []
        for i, z in enumerate(zones):
            items.append((normalize(z.exact - orb), (i, True)))
            items.append((normalize(z.exact + orb), (i, False)))
        self.edges = _Targets.build(items)

    def tracker(
        self, point: ChartPoint, windows: list[TransitWindow], events: list[TransitEvent]
    ) -> _Tracker:
        return _Tracker(self, point, windows, events)


class _Tracker:
    """Open windows of one transiting body while its scan advances."""

    def __init__(
        self,
        edges: _Windows,
        point: ChartPoint,
        windows: list[TransitWindow],
        events: list[TransitEvent],
    ) -> None:
        self.e = edges
        self.point = point
        self.windows = windows
        self.events = events
        self.open: dict[int, float | None] = {}

    def begin(self, lon: float) -> None:
        for i, z in enumerate(self.e.zones):
            if abs(signed_delta(lon, z.exact)) <= self.e.orb:
                self.open[i] = None

    def cross(self, t: float, zone: int, lower: bool, forward: bool) -> None:
        """Entering when moving forward over the lower edge or backward over the upper one."""
        if lower == forward:
            self.open.setdefault(zone, t)
        elif zone in self.open:
            self._close(zone, self.open.pop(zone), t)

    def finish(self) -> None:
        for zone, start in sorted(self.open.items()):
            self._close(zone, start, None)
        self.open.clear()

    def _close(self, zone: int, start: float | None, end: float | None) -> None:
        z = self.e.zones[zone]
        self.windows.append(
            TransitWindow(self.point, z.natal_point, z.aspect, start, end, (), False)
        )
        if len(self.windows) + len(self.events) > MAX_EVENTS:
            raise RangeTooLargeError(
                f"more than {MAX_EVENTS} events and windows; use a shorter period or fewer "
                "bodies or aspects"
            )


@dataclass(frozen=True, slots=True)
class _Stars:
    """The stars as moving targets (ADR-0063).

    Precession moves every star by about the same rate in longitude, so the scan watches the
    body's longitude minus ``rate`` times the elapsed time against the stars at the search
    start; each crossing is then solved against the star's exact position.
    """

    start: float
    rate: float  # degrees/day, mean over the stars
    targets: _Targets  # longitudes at ``start``, labelled by star
    options: engine.CalcOptions

    @classmethod
    def build(
        cls, start_jd: float, end_jd: float, options: engine.CalcOptions
    ) -> tuple[_Stars | None, tuple[ChartWarning, ...]]:
        first, warnings = calc_star_positions(start_jd, options)
        if not first:
            return None, warnings
        last, warnings = calc_star_positions(end_jd, options)
        if not last:
            return None, warnings
        drift = sum(
            signed_delta(b.longitude, a.longitude) for a, b in zip(first, last, strict=True)
        )
        rate = drift / len(first) / (end_jd - start_jd)
        return cls(
            start_jd, rate, _Targets.build([(s.longitude, s.star) for s in first]), options
        ), ()

    def shifted(self, s: _Sample) -> float:
        return normalize(s.lon - self.rate * (s.t - self.start))

    def longitude(self, star: engine.FixedStar, t: float) -> float:
        return engine.calc_fixed_stars(t, (star,), self.options)[0].longitude


@dataclass(frozen=True, slots=True)
class _Level:
    """A declination a transiting body may reach: a natal body's, or its opposite (ADR-0063)."""

    value: float
    natal_point: ChartPoint
    kind: EventKind


@dataclass(frozen=True, slots=True)
class _Extra:
    """Star and declination events of one body (ADR-0063)."""

    stars: _Stars | None
    levels: tuple[_Level, ...]
    declination: _Sampler


def _search_body(
    point: ChartPoint,
    sample: _Sampler,
    start_jd: float,
    end_jd: float,
    targets: _Targets,
    signs: _Targets,
    kinds: frozenset[EventKind],
    events: list[TransitEvent],
    tracker: _Tracker | None = None,
    extra: _Extra | None = None,
) -> None:
    """Append ``point``'s events to ``events``; a body that cannot be computed is skipped.

    ``tracker`` (ADR-0057) receives the window edges crossed, in time order within each step.
    """
    first = sample(start_jd)
    if first is None:
        return
    if tracker is not None:
        tracker.begin(first[0])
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

    def dec_at(t: float) -> tuple[float, float]:
        assert extra is not None
        value = extra.declination(t)
        if value is None:
            raise engine.BodyUnavailableError(sample.body, "outside its ephemeris range")
        return value

    levels = () if extra is None else extra.levels
    stars = None if extra is None else extra.stars
    a = _Sample(start_jd, *first)
    da = _Sample(start_jd, *dec_at(start_jd)) if levels else None
    for i in range(1, count + 1):
        tb = min(start_jd + i * step, end_jd)
        b = _Sample(tb, *at(tb))
        arc = signed_delta(b.lon, a.lon)
        if stars is not None:
            sa, sb = stars.shifted(a), stars.shifted(b)
            for index in stars.targets.crossed(sa, signed_delta(sb, sa)):
                star = stars.targets.labels[index]
                add(EventKind.STAR, _solve_star(at, a, b, star, stars), star=star)
        if da is not None:
            db = _Sample(tb, *dec_at(tb))
            for level in levels:
                fa, fb = da.lon - level.value, db.lon - level.value
                if fa != 0.0 and (fb == 0.0 or (fa > 0.0) != (fb > 0.0)):
                    t = solve_root(partial(_level_offset, dec_at, level.value), da.t, db.t, fa, fb)
                    add(level.kind, t, natal_point=level.natal_point)
            da = db
        if tracker is not None:
            edges = tracker.e.edges
            crossings = sorted(
                (_solve_longitude(at, a, b, edges.longitudes[index]), edges.labels[index])
                for index in edges.crossed(a.lon, arc)
            )
            for t, (zone, lower) in crossings:
                tracker.cross(t, zone, lower, arc > 0)
        if EventKind.ASPECT in kinds:
            for index in targets.crossed(a.lon, arc):
                natal_point, aspect = targets.labels[index]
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
    if tracker is not None:
        tracker.finish()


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


def _level_offset(
    dec_at: Callable[[float], tuple[float, float]], level: float, t: float
) -> tuple[float, float]:
    """Declination minus ``level`` and its speed, at ``t``."""
    value, speed = dec_at(t)
    return value - level, speed


def _solve_star(
    at: Callable[[float], tuple[float, float]],
    a: _Sample,
    b: _Sample,
    star: engine.FixedStar,
    stars: _Stars,
) -> float:
    """Time between samples ``a`` and ``b`` when the body reaches ``star``'s longitude."""

    def exact(t: float) -> tuple[float, float]:
        lon, speed = at(t)
        return signed_delta(lon, stars.longitude(star, t)), speed - stars.rate

    fa, fb = exact(a.t)[0], exact(b.t)[0]
    if fa != 0.0 and fb != 0.0 and (fa > 0.0) == (fb > 0.0):
        # The shifted scan saw a crossing the exact positions do not bracket (a crossing
        # within arcseconds of a sample): the nearer end is the answer to that precision.
        return a.t if abs(fa) < abs(fb) else b.t
    return solve_root(exact, a.t, b.t, fa, fb)


def _speed_slope(at: Callable[[float], tuple[float, float]], t: float) -> tuple[float, float]:
    """Speed and its derivative (central difference of one minute)."""
    h = 1.0 / 1440.0
    return at(t)[1], (at(t + h)[1] - at(t - h)[1]) / (2 * h)
