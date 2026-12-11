"""Natal chart assembly: positions, angles, houses, aspects and warnings (ADR-0005, ADR-0017).

Takes an already-resolved UTC instant and observer point; resolving places and local time is the
caller's job (``astroengine.geo``), so this module stays independent of the place database.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from astroengine import engine
from astroengine.domain.aspects import Aspect, AspectConfig, AspectPoint, find_aspects
from astroengine.domain.zodiac import ZodiacPosition, house_of, normalize, zodiac_position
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


@dataclass(frozen=True, slots=True)
class BodyResult:
    point: ChartPoint
    position: ZodiacPosition
    latitude: float
    distance_au: float
    speed_longitude: float
    retrograde: bool
    house: int


@dataclass(frozen=True, slots=True)
class AngleResult:
    point: ChartPoint
    position: ZodiacPosition


@dataclass(frozen=True, slots=True)
class HousesResult:
    requested_system: HouseSystem
    system: HouseSystem  # differs after the polar fallback (ADR-0006)
    cusps: tuple[ZodiacPosition, ...]  # 12, cusps[0] is house 1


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


def calc_chart(moment: datetime, place: GeoPoint, settings: ChartSettings | None = None) -> Chart:
    """Natal chart for an aware ``moment`` at ``place``.

    Raises ``engine.InvalidDateError`` for dates the engine cannot convert, and other
    ``engine.EngineError`` subclasses for calculation failures.
    """
    settings = settings or ChartSettings()
    jd_ut = engine.julian_day_ut(moment)
    options = engine.CalcOptions(
        zodiac=settings.zodiac,
        ayanamsa=settings.ayanamsa,
        topocentric=place if settings.observer is Observer.TOPOCENTRIC else None,
    )

    wanted = (
        *_PLANETS,
        (ChartPoint.NORTH_NODE, _NODE_BODY[settings.node]),
        (ChartPoint.CHIRON, Body.CHIRON),
        (ChartPoint.LILITH, _LILITH_BODY[settings.lilith]),
    )
    point_of = {body: point for point, body in wanted}
    positions = engine.calc_positions(
        jd_ut, tuple(body for _, body in wanted), options, optional=OPTIONAL_BODIES
    )
    houses = engine.calc_houses(jd_ut, place, settings.house_system, options)
    cusps = houses.cusps

    bodies: list[BodyResult] = []
    aspect_points: list[AspectPoint] = []
    for pos in positions.bodies:
        point = point_of[pos.body]
        bodies.append(_body(point, pos.longitude, pos, cusps))
        aspect_points.append(_aspect_point(point, pos.longitude, pos.speed_longitude))
        if point is ChartPoint.NORTH_NODE:
            # The south node is the point opposite, moving with the north node.
            south = normalize(pos.longitude + 180.0)
            bodies.append(_body(ChartPoint.SOUTH_NODE, south, pos, cusps, mirror=True))

    angles = (
        AngleResult(ChartPoint.ASCENDANT, zodiac_position(houses.ascendant)),
        AngleResult(ChartPoint.MC, zodiac_position(houses.mc)),
        AngleResult(ChartPoint.DESCENDANT, zodiac_position(houses.ascendant + 180.0)),
        AngleResult(ChartPoint.IC, zodiac_position(houses.mc + 180.0)),
    )
    # South node, descendant and IC only mirror other points' aspects: not aspected (ADR-0018).
    aspect_points.append(
        _aspect_point(ChartPoint.ASCENDANT, houses.ascendant, houses.ascendant_speed)
    )
    aspect_points.append(_aspect_point(ChartPoint.MC, houses.mc, houses.mc_speed))

    warnings = tuple(
        ChartWarning(w.code, w.message) for w in (*positions.warnings, *houses.warnings)
    )
    return Chart(
        jd_ut=jd_ut,
        settings=settings,
        bodies=tuple(bodies),
        angles=angles,
        houses=HousesResult(
            requested_system=houses.requested_system,
            system=houses.system,
            cusps=tuple(zodiac_position(c) for c in cusps),
        ),
        aspects=find_aspects(aspect_points, settings.aspects),
        warnings=warnings,
    )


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


def _aspect_point(point: ChartPoint, longitude: float, speed: float) -> AspectPoint:
    return AspectPoint(point.value, longitude, speed, luminary=point in LUMINARIES)
