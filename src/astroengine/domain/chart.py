"""Natal chart assembly: positions, angles, houses, aspects and warnings (ADR-0005, ADR-0017).

Takes an already-resolved UTC instant and observer point; resolving places and local time is the
caller's job (``astroengine.geo``), so this module stays independent of the place database.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

from astroengine import engine
from astroengine.domain.aspects import Aspect, AspectConfig, AspectPoint, find_aspects
from astroengine.domain.factors import (
    RULER_NAMES,
    Dignity,
    Factors,
    FortuneFormula,
    Rulership,
    calc_factors,
    dignities,
)
from astroengine.domain.zodiac import Sign, ZodiacPosition, house_of, normalize, zodiac_position
from astroengine.engine import Ayanamsa, Body, GeoPoint, HouseSystem, Zodiac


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
OPTIONAL_BODIES = frozenset({Body.CHIRON})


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
class Chart:
    jd_ut: float
    settings: ChartSettings
    bodies: tuple[BodyResult, ...]
    angles: tuple[AngleResult, ...]  # ascendant, mc, descendant, ic
    houses: HousesResult
    aspects: tuple[Aspect, ...]
    warnings: tuple[ChartWarning, ...]
    factors: Factors  # sect, lots, Vertex, lunar phase (ADR-0051)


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
    bodies = tuple(body_of(p, settings) for p in points)
    point_of = dict(zip(bodies, points, strict=True))
    positions = engine.calc_positions(jd_ut, bodies, options, optional=OPTIONAL_BODIES)
    return (
        tuple((point_of[pos.body], pos) for pos in positions.bodies),
        tuple(ChartWarning(w.code, w.message) for w in positions.warnings),
    )


def calc_chart_jd(jd_ut: float, place: GeoPoint, settings: ChartSettings | None = None) -> Chart:
    """Natal chart for a Julian Day (UT) at ``place``; see ``calc_chart``."""
    settings = settings or ChartSettings()
    options = calc_options(settings, place)
    positions, body_warnings = calc_points(jd_ut, BODY_POINTS, options, settings)
    houses = engine.calc_houses(jd_ut, place, settings.house_system, options)
    cusps = houses.cusps

    bodies: list[BodyResult] = []
    for point, pos in positions:
        bodies.append(_body(point, pos.longitude, pos, cusps))
        if point is ChartPoint.NORTH_NODE:
            # The south node is the point opposite, moving with the north node.
            south = normalize(pos.longitude + 180.0)
            bodies.append(_body(ChartPoint.SOUTH_NODE, south, pos, cusps, mirror=True))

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
    )
    return replace(chart, aspects=find_aspects(aspect_points(chart), settings.aspects))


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
    *,
    mirror: bool = False,
) -> BodyResult:
    return BodyResult(
        point=point,
        position=zodiac_position(longitude),
        latitude=-pos.latitude if mirror else pos.latitude,
        distance_au=pos.distance_au,
        speed_longitude=pos.speed_longitude,
        retrograde=pos.retrograde,
        house=house_of(longitude, cusps),
    )


def aspect_point(point: ChartPoint, longitude: float, speed: float) -> AspectPoint:
    return AspectPoint(point.value, longitude, speed, luminary=point in LUMINARIES)
