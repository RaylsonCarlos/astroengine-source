"""Natal chart assembly: positions, angles, houses, aspects and warnings (ADR-0005, ADR-0017).

Takes an already-resolved UTC instant and observer point; resolving places and local time is the
caller's job (``astroengine.geo``), so this module stays independent of the place database.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

from astroengine import engine
from astroengine.domain.aspects import (
    DEFAULT_DECLINATION_ORB,
    Aspect,
    AspectConfig,
    AspectPoint,
    DeclinationAspect,
    DeclinationPoint,
    DeclinationType,
    find_aspects,
    find_declination_aspects,
)
from astroengine.domain.factors import (
    RULER_NAMES,
    Dignity,
    Factors,
    FortuneFormula,
    LotName,
    Rulership,
    calc_factors,
    dignities,
)
from astroengine.domain.patterns import (
    AspectPattern,
    PatternPoint,
    PatternSettings,
    find_patterns,
)
from astroengine.domain.zodiac import (
    Sign,
    ZodiacPosition,
    house_of,
    normalize,
    signed_delta,
    zodiac_position,
)
from astroengine.engine import Ayanamsa, Body, FixedStar, GeoPoint, HouseSystem, Zodiac


class NodeType(StrEnum):
    TRUE = "true"  # default (ADR-0006)
    MEAN = "mean"


class LilithType(StrEnum):
    MEAN = "mean"  # default, Mean Black Moon (ADR-0006)
    OSCULATING = "osculating"


class Observer(StrEnum):
    GEOCENTRIC = "geocentric"  # default (ADR-0006)
    TOPOCENTRIC = "topocentric"


class ChartPoint(StrEnum):
    """Public names of chart points. Node and Lilith variants are given by the settings."""

    SUN = "sun"
    MOON = "moon"
    MERCURY = "mercury"
    VENUS = "venus"
    MARS = "mars"
    JUPITER = "jupiter"
    SATURN = "saturn"
    URANUS = "uranus"
    NEPTUNE = "neptune"
    PLUTO = "pluto"
    NORTH_NODE = "north_node"
    SOUTH_NODE = "south_node"
    CHIRON = "chiron"
    LILITH = "lilith"
    CERES = "ceres"  # asteroids only when requested (ADR-0060)
    PALLAS = "pallas"
    JUNO = "juno"
    VESTA = "vesta"
    ASCENDANT = "ascendant"
    MC = "mc"
    DESCENDANT = "descendant"
    IC = "ic"


LUMINARIES = frozenset({ChartPoint.SUN, ChartPoint.MOON})

RULERS: dict[Rulership, dict[Sign, ChartPoint]] = {
    scheme: {sign: ChartPoint(name) for sign, name in rulers.items()}
    for scheme, rulers in RULER_NAMES.items()
}

_PLANETS: tuple[tuple[ChartPoint, Body], ...] = (
    (ChartPoint.SUN, Body.SUN),
    (ChartPoint.MOON, Body.MOON),
    (ChartPoint.MERCURY, Body.MERCURY),
    (ChartPoint.VENUS, Body.VENUS),
    (ChartPoint.MARS, Body.MARS),
    (ChartPoint.JUPITER, Body.JUPITER),
    (ChartPoint.SATURN, Body.SATURN),
    (ChartPoint.URANUS, Body.URANUS),
    (ChartPoint.NEPTUNE, Body.NEPTUNE),
    (ChartPoint.PLUTO, Body.PLUTO),
)
_NODE_BODY = {NodeType.TRUE: Body.TRUE_NODE, NodeType.MEAN: Body.MEAN_NODE}
_LILITH_BODY = {LilithType.MEAN: Body.MEAN_LILITH, LilithType.OSCULATING: Body.OSCULATING_LILITH}

# Bodies the chart is still valid without (ADR-0017): left out with a warning.
OPTIONAL_BODIES = frozenset({Body.CHIRON, Body.CERES, Body.PALLAS, Body.JUNO, Body.VESTA})

# ADR-0060: the four asteroids a chart can add, in response order.
ASTEROIDS: tuple[ChartPoint, ...] = (
    ChartPoint.CERES,
    ChartPoint.PALLAS,
    ChartPoint.JUNO,
    ChartPoint.VESTA,
)
ASTEROID_MAX_ORB = 3.0
_ASTEROID_BODIES = dict(
    zip(ASTEROIDS, (Body.CERES, Body.PALLAS, Body.JUNO, Body.VESTA), strict=True)
)
DEFAULT_STAR_ORB = 1.0
MIN_STAR_ORB = 0.1
MAX_STAR_ORB = 2.0


@dataclass(frozen=True, slots=True)
class ChartSettings:
    """Every calculation option, defaults included (ADR-0006)."""

    zodiac: Zodiac = Zodiac.TROPICAL
    ayanamsa: Ayanamsa = Ayanamsa.LAHIRI  # used only when zodiac is sidereal
    house_system: HouseSystem = HouseSystem.PLACIDUS
    node: NodeType = NodeType.TRUE
    lilith: LilithType = LilithType.MEAN
    observer: Observer = Observer.GEOCENTRIC
    aspects: AspectConfig = field(default_factory=AspectConfig)
    rulership: Rulership = Rulership.MODERN  # ADR-0047, ADR-0051
    fortune: FortuneFormula = FortuneFormula.REVERSED  # ADR-0051
    declination_aspects: tuple[DeclinationType, ...] = ()  # ADR-0059: off by default
    declination_orb: float = DEFAULT_DECLINATION_ORB
    asteroids: tuple[ChartPoint, ...] = ()  # ADR-0060: a subset of ASTEROIDS, in that order
    fixed_stars: bool = False
    star_orb: float = DEFAULT_STAR_ORB
    patterns: PatternSettings = field(default_factory=PatternSettings)  # ADR-0068: off here
    lots: tuple[LotName, ...] = ()  # ADR-0073: lots besides Fortune; off here, all in the API


@dataclass(frozen=True, slots=True)
class BodyResult:
    point: ChartPoint
    position: ZodiacPosition
    latitude: float
    distance_au: float
    speed_longitude: float
    retrograde: bool
    house: int
    dignities: tuple[Dignity, ...] = ()  # ADR-0051; set by ``dignified``
    # ADR-0059: computed for charts of a real sky (natal, returns); None for derived charts.
    declination: float | None = None
    out_of_bounds: bool = False


@dataclass(frozen=True, slots=True)
class AngleResult:
    point: ChartPoint
    position: ZodiacPosition
    speed: float = 0.0  # degrees/day (aspect motion, ADR-0018)


@dataclass(frozen=True, slots=True)
class HousesResult:
    requested_system: HouseSystem
    system: HouseSystem  # differs after the polar fallback (ADR-0006)
    cusps: tuple[ZodiacPosition, ...]  # 12, cusps[0] is house 1
    armc: float = 0.0  # right ascension of the MC (progressed angles, ADR-0036)


@dataclass(frozen=True, slots=True)
class ChartWarning:
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class StarContact:
    point: ChartPoint
    orb: float  # |star longitude - point longitude|


@dataclass(frozen=True, slots=True)
class StarResult:
    star: FixedStar  # re-exported by the domain for readers of chart results
    position: ZodiacPosition
    magnitude: float
    conjunctions: tuple[StarContact, ...]


@dataclass(frozen=True, slots=True)
class Chart:
    jd_ut: float
    settings: ChartSettings
    bodies: tuple[BodyResult, ...]
    angles: tuple[AngleResult, ...]  # ascendant, mc, descendant, ic
    houses: HousesResult
    aspects: tuple[Aspect, ...]
    warnings: tuple[ChartWarning, ...]
    factors: Factors  # sect, lots, Vertex, lunar phase (ADR-0051)
    declination_aspects: tuple[DeclinationAspect, ...] = ()  # ADR-0059, when requested
    fixed_stars: tuple[StarResult, ...] = ()  # ADR-0060: stars conjunct some point, if requested
    obliquity: float = 0.0  # true obliquity of the date (ADR-0066); 0 in derived charts
    aspect_patterns: tuple[AspectPattern, ...] = ()  # ADR-0068


def dignified(bodies: tuple[BodyResult, ...], rulership: Rulership) -> tuple[BodyResult, ...]:
    """``bodies`` with their essential dignities (ADR-0051)."""
    return tuple(
        replace(b, dignities=dignities(b.point.value, b.position.sign, rulership)) for b in bodies
    )


def chart_factors(
    bodies: tuple[BodyResult, ...],
    ascendant: float,
    vertex: float,
    cusps: tuple[float, ...],
    settings: ChartSettings,
    illumination: float | None,
) -> Factors:
    """ADR-0051 factors of a chart whose points are ``bodies`` and ``ascendant``."""
    return calc_factors(
        {b.point.value: b.position.longitude for b in bodies},
        ascendant,
        vertex,
        cusps,
        settings.fortune,
        illumination,
        settings.lots,
    )


def calc_chart(moment: datetime, place: GeoPoint, settings: ChartSettings | None = None) -> Chart:
    """Natal chart for an aware ``moment`` at ``place``.

    Raises ``engine.InvalidDateError`` for dates the engine cannot convert, and other
    ``engine.EngineError`` subclasses for calculation failures.
    """
    return calc_chart_jd(engine.julian_day_ut(moment), place, settings)


def calc_options(settings: ChartSettings, place: GeoPoint) -> engine.CalcOptions:
    return engine.CalcOptions(
        zodiac=settings.zodiac,
        ayanamsa=settings.ayanamsa,
        topocentric=place if settings.observer is Observer.TOPOCENTRIC else None,
    )


def body_of(point: ChartPoint, settings: ChartSettings) -> Body:
    """Engine body behind a chart point (node and Lilith variants per ``settings``)."""
    if point is ChartPoint.NORTH_NODE:
        return _NODE_BODY[settings.node]
    if point is ChartPoint.LILITH:
        return _LILITH_BODY[settings.lilith]
    if point in _ASTEROID_BODIES:
        return _ASTEROID_BODIES[point]
    for p, body in (*_PLANETS, (ChartPoint.CHIRON, Body.CHIRON)):
        if p is point:
            return body
    raise ValueError(f"{point.value} is not a body")


# Chart bodies in response order, without the south node (derived from the north node).
BODY_POINTS: tuple[ChartPoint, ...] = (
    *(p for p, _ in _PLANETS),
    ChartPoint.NORTH_NODE,
    ChartPoint.CHIRON,
    ChartPoint.LILITH,
)


def calc_points(
    jd_ut: float,
    points: tuple[ChartPoint, ...],
    options: engine.CalcOptions,
    settings: ChartSettings,
) -> tuple[tuple[tuple[ChartPoint, engine.BodyPosition], ...], tuple[ChartWarning, ...]]:
    """Positions of chart ``points`` (bodies only), in the order given; Chiron optional."""
    found, warnings, _ = calc_points_obliquity(jd_ut, points, options, settings)
    return found, warnings


def chart_body_points(settings: ChartSettings) -> tuple[ChartPoint, ...]:
    """The bodies a chart computes: ``BODY_POINTS`` and the requested asteroids (ADR-0060)."""
    return BODY_POINTS + tuple(a for a in ASTEROIDS if a in settings.asteroids)


def calc_points_obliquity(
    jd_ut: float,
    points: tuple[ChartPoint, ...],
    options: engine.CalcOptions,
    settings: ChartSettings,
) -> tuple[tuple[tuple[ChartPoint, engine.BodyPosition], ...], tuple[ChartWarning, ...], float]:
    """``calc_points`` plus the true obliquity of the date."""
    bodies = tuple(body_of(p, settings) for p in points)
    point_of = dict(zip(bodies, points, strict=True))
    positions = engine.calc_positions(jd_ut, bodies, options, optional=OPTIONAL_BODIES)
    return (
        tuple((point_of[pos.body], pos) for pos in positions.bodies),
        tuple(ChartWarning(w.code, w.message) for w in positions.warnings),
        positions.obliquity,
    )


def calc_chart_jd(jd_ut: float, place: GeoPoint, settings: ChartSettings | None = None) -> Chart:
    """Natal chart for a Julian Day (UT) at ``place``; see ``calc_chart``."""
    settings = settings or ChartSettings()
    options = calc_options(settings, place)
    positions, body_warnings, obliquity = calc_points_obliquity(
        jd_ut, chart_body_points(settings), options, settings
    )
    houses = engine.calc_houses(jd_ut, place, settings.house_system, options)
    cusps = houses.cusps

    bodies: list[BodyResult] = []
    for point, pos in positions:
        bodies.append(_body(point, pos.longitude, pos, cusps, obliquity))
        if point is ChartPoint.NORTH_NODE:
            # The south node is the point opposite, moving with the north node.
            south = normalize(pos.longitude + 180.0)
            bodies.append(_body(ChartPoint.SOUTH_NODE, south, pos, cusps, obliquity, mirror=True))

    asc, mc = houses.ascendant, houses.mc
    angles = (
        AngleResult(ChartPoint.ASCENDANT, zodiac_position(asc), houses.ascendant_speed),
        AngleResult(ChartPoint.MC, zodiac_position(mc), houses.mc_speed),
        AngleResult(ChartPoint.DESCENDANT, zodiac_position(asc + 180.0), houses.ascendant_speed),
        AngleResult(ChartPoint.IC, zodiac_position(mc + 180.0), houses.mc_speed),
    )
    rated = dignified(tuple(bodies), settings.rulership)
    illumination = engine.moon_illumination(jd_ut, options)
    chart = Chart(
        jd_ut=jd_ut,
        settings=settings,
        bodies=rated,
        angles=angles,
        houses=HousesResult(
            requested_system=houses.requested_system,
            system=houses.system,
            cusps=tuple(zodiac_position(c) for c in cusps),
            armc=houses.armc,
        ),
        aspects=(),
        warnings=(*body_warnings, *(ChartWarning(w.code, w.message) for w in houses.warnings)),
        factors=chart_factors(rated, asc, houses.vertex, cusps, settings, illumination),
        obliquity=obliquity,
    )
    stars, star_warnings = (
        star_contacts(jd_ut, options, chart_longitudes(chart), settings.star_orb)
        if settings.fixed_stars
        else ((), ())
    )
    aspects = chart_aspects(aspect_points(chart), settings.aspects)
    return replace(
        chart,
        aspects=aspects,
        aspect_patterns=find_patterns(
            pattern_points(
                [(b.point, b.position.longitude, b.house) for b in chart.bodies],
                [(a.point, a.position.longitude) for a in chart.angles],
                tuple(c.longitude for c in chart.houses.cusps),
            ),
            aspects,
            settings.patterns,
        ),
        declination_aspects=find_declination_aspects(
            declination_points(chart), settings.declination_aspects, settings.declination_orb
        ),
        fixed_stars=stars,
        warnings=(*chart.warnings, *star_warnings),
    )


def chart_aspects(points: tuple[AspectPoint, ...], config: AspectConfig) -> tuple[Aspect, ...]:
    """Aspects of a chart (ADR-0018).

    Asteroids aspect only the other points, and only within 3 degrees (ADR-0060).
    """
    return asteroid_rule(find_aspects(points, config))


_ASTEROID_NAMES = frozenset(a.value for a in ASTEROIDS)


def asteroid_rule(aspects: Iterable[Aspect]) -> tuple[Aspect, ...]:
    """ADR-0060 for any aspect list (ADR-0063): no asteroid pair, asteroid orbs at most 3°."""
    names = _ASTEROID_NAMES
    return tuple(
        a
        for a in aspects
        if not (a.first in names and a.second in names)
        and (a.orb <= ASTEROID_MAX_ORB or not (a.first in names or a.second in names))
    )


def chart_longitudes(chart: Chart) -> tuple[tuple[ChartPoint, float], ...]:
    """Bodies and angles of a chart with their longitudes (star contacts, ADR-0060)."""
    return tuple((b.point, b.position.longitude) for b in chart.bodies) + tuple(
        (a.point, a.position.longitude) for a in chart.angles
    )


DECLINATIONS_UNAVAILABLE = ChartWarning(
    "declinations_unavailable",
    "Derived points (midpoint composite, solar arc) have no declination; declination aspects "
    "were left out.",
)
STARS_UNAVAILABLE = ChartWarning(
    "fixed_stars_unavailable",
    "The fixed-star data file is unavailable; fixed stars were left out.",
)


def calc_star_positions(
    jd_ut: float, options: engine.CalcOptions
) -> tuple[tuple[engine.StarPosition, ...], tuple[ChartWarning, ...]]:
    """The 22 stars of ADR-0060 at ``jd_ut``; none, with a warning, without the data file."""
    try:
        return engine.calc_fixed_stars(jd_ut, tuple(engine.FixedStar), options), ()
    except engine.StarsUnavailableError:
        return (), (STARS_UNAVAILABLE,)


def star_contacts(
    jd_ut: float,
    options: engine.CalcOptions,
    points: Iterable[tuple[ChartPoint, float]],
    orb: float,
) -> tuple[tuple[StarResult, ...], tuple[ChartWarning, ...]]:
    """Stars of ADR-0060 at ``jd_ut`` conjunct one of ``points`` within ``orb``, in star order."""
    positions, warnings = calc_star_positions(jd_ut, options)
    return stars_touching(positions, points, orb), warnings


def stars_touching(
    positions: Iterable[engine.StarPosition],
    points: Iterable[tuple[ChartPoint, float]],
    orb: float,
) -> tuple[StarResult, ...]:
    """Stars conjunct one of ``points`` within ``orb`` (by longitude), in star order."""
    points = tuple(points)
    out: list[StarResult] = []
    for star in positions:
        contacts = tuple(
            StarContact(point, abs(signed_delta(star.longitude, lon)))
            for point, lon in points
            if abs(signed_delta(star.longitude, lon)) <= orb
        )
        if contacts:
            out.append(
                StarResult(star.star, zodiac_position(star.longitude), star.magnitude, contacts)
            )
    return tuple(out)


def declination_points(chart: Chart) -> tuple[DeclinationPoint, ...]:
    """Bodies taking part in declination aspects (ADR-0059): no mirror points, no angles."""
    return tuple(
        DeclinationPoint(b.point.value, b.declination)
        for b in chart.bodies
        if b.point not in _MIRRORS and b.declination is not None
    )


# Points that take part in aspects (ADR-0018): never the mirror points.
_MIRRORS = frozenset({ChartPoint.SOUTH_NODE, ChartPoint.DESCENDANT, ChartPoint.IC})


def aspect_points(chart: Chart, *, fixed: bool = False) -> tuple[AspectPoint, ...]:
    """The chart's ADR-0018 aspect points, in order; ``fixed`` sets every speed to 0 (ADR-0034)."""
    points = [
        aspect_point(b.point, b.position.longitude, b.speed_longitude)
        for b in chart.bodies
        if b.point not in _MIRRORS
    ] + [
        aspect_point(a.point, a.position.longitude, a.speed)
        for a in chart.angles
        if a.point not in _MIRRORS
    ]
    if fixed:
        return tuple(replace(p, speed=0.0) for p in points)
    return tuple(points)


def _body(
    point: ChartPoint,
    longitude: float,
    pos: engine.BodyPosition,
    cusps: tuple[float, ...],
    obliquity: float,
    *,
    mirror: bool = False,
) -> BodyResult:
    declination = -pos.declination if mirror else pos.declination
    return BodyResult(
        point=point,
        position=zodiac_position(longitude),
        latitude=-pos.latitude if mirror else pos.latitude,
        distance_au=pos.distance_au,
        speed_longitude=pos.speed_longitude,
        retrograde=pos.retrograde,
        house=house_of(longitude, cusps),
        declination=declination,
        out_of_bounds=abs(declination) > obliquity,
    )


_PLANET_POINTS = frozenset(p for p, _ in _PLANETS)


def pattern_points(
    bodies: Iterable[tuple[ChartPoint, float, int]],
    angles: Iterable[tuple[ChartPoint, float]],
    cusps: tuple[float, ...],
) -> tuple[PatternPoint, ...]:
    """Points for ``find_patterns`` (ADR-0068), in chart order: bodies (point, longitude, house)
    then angles; mirror points never take part, asteroids only in stellia (never, being no
    planets)."""
    out = [
        PatternPoint(
            point.value,
            zodiac_position(lon).sign,
            house,
            planet=point in _PLANET_POINTS,
            extended=point not in _MIRRORS and point not in ASTEROIDS,
        )
        for point, lon, house in bodies
    ]
    out += [
        PatternPoint(
            point.value,
            zodiac_position(lon).sign,
            house_of(lon, cusps),
            planet=False,
            extended=point not in _MIRRORS,
        )
        for point, lon in angles
    ]
    return tuple(out)


def aspect_point(point: ChartPoint, longitude: float, speed: float) -> AspectPoint:
    return AspectPoint(point.value, longitude, speed, luminary=point in LUMINARIES)
