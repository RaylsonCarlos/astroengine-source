"""Synastry, midpoint composite and Davison charts (ADR-0034, ADR-0038)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain.aspects import (
    Aspect,
    AspectConfig,
    DeclinationAspect,
    find_cross_aspects,
    find_cross_declination_aspects,
)
from astroengine.domain.chart import (
    DECLINATIONS_UNAVAILABLE,
    AngleResult,
    Chart,
    ChartPoint,
    ChartSettings,
    ChartWarning,
    HousesResult,
    StarResult,
    aspect_point,
    aspect_points,
    asteroid_rule,
    calc_chart_jd,
    calc_options,
    chart_aspects,
    declination_points,
    pattern_points,
    star_contacts,
)
from astroengine.domain.factors import Dignity, Factors, calc_factors, dignities
from astroengine.domain.patterns import AspectPattern, find_patterns
from astroengine.domain.zodiac import ZodiacPosition, house_of, midpoint, zodiac_position
from astroengine.engine import GeoPoint


class CompositeMethod(StrEnum):
    MIDPOINT = "midpoint"  # default (ADR-0038)
    DAVISON = "davison"


class CompositeHouses(StrEnum):
    DERIVED = "derived"  # default: from the composite MC at the composite latitude
    MIDPOINTS = "midpoints"  # cusp-by-cusp midpoints


class DavisonLocation(StrEnum):
    GREAT_CIRCLE = "great_circle"  # default
    ARITHMETIC = "arithmetic"


@dataclass(frozen=True, slots=True)
class Overlay:
    point: ChartPoint
    house: int  # house of the other chart


@dataclass(frozen=True, slots=True)
class Synastry:
    aspects: tuple[Aspect, ...]  # first = point of the first chart; motion is meaningless
    first_in_second: tuple[Overlay, ...]
    second_in_first: tuple[Overlay, ...]
    declination_aspects: tuple[DeclinationAspect, ...] = ()  # ADR-0059; first = first chart


def calc_synastry(first: Chart, second: Chart, config: AspectConfig) -> Synastry:
    """Cross aspects and overlays; declination aspects per the first chart's settings."""
    s = first.settings
    return Synastry(
        aspects=asteroid_rule(
            find_cross_aspects(
                aspect_points(first, fixed=True), aspect_points(second, fixed=True), config
            )
        ),
        first_in_second=_overlay(first, second),
        second_in_first=_overlay(second, first),
        declination_aspects=find_cross_declination_aspects(
            declination_points(first),
            declination_points(second),
            s.declination_aspects,
            s.declination_orb,
        ),
    )


def _overlay(chart: Chart, other: Chart) -> tuple[Overlay, ...]:
    cusps = tuple(c.longitude for c in other.houses.cusps)
    return tuple(
        Overlay(ChartPoint(p.name), house_of(p.longitude, cusps)) for p in aspect_points(chart)
    )


@dataclass(frozen=True, slots=True)
class CompositeBody:
    point: ChartPoint
    position: ZodiacPosition
    house: int
    dignities: tuple[Dignity, ...] = ()  # ADR-0051


@dataclass(frozen=True, slots=True)
class Composite:
    bodies: tuple[CompositeBody, ...]
    angles: tuple[AngleResult, ...]
    houses: HousesResult
    aspects: tuple[Aspect, ...]  # motion is meaningless (ADR-0038)
    warnings: tuple[ChartWarning, ...]
    factors: Factors  # no illumination: not a real sky (ADR-0055)
    fixed_stars: tuple[StarResult, ...] = ()  # ADR-0063, stars at the mean of the two births
    aspect_patterns: tuple[AspectPattern, ...] = ()  # ADR-0068


def geo_midpoint(a: GeoPoint, b: GeoPoint, method: DavisonLocation) -> GeoPoint:
    """Midpoint of two places (ADR-0038); antipodal places fall back to the arithmetic mean."""
    if method is DavisonLocation.GREAT_CIRCLE:
        vectors = [_vector(p) for p in (a, b)]
        x, y, z = (vectors[0][i] + vectors[1][i] for i in range(3))
        norm = math.sqrt(x * x + y * y + z * z)
        if norm > 1e-9:
            lat = math.degrees(math.asin(max(-1.0, min(1.0, z / norm))))
            lon = math.degrees(math.atan2(y, x))
            return GeoPoint(lat, lon, (a.altitude_m + b.altitude_m) / 2.0)
    lon = midpoint(a.longitude % 360.0, b.longitude % 360.0)
    return GeoPoint(
        (a.latitude + b.latitude) / 2.0,
        lon - 360.0 if lon > 180.0 else lon,
        (a.altitude_m + b.altitude_m) / 2.0,
    )


def _vector(p: GeoPoint) -> tuple[float, float, float]:
    lat, lon = math.radians(p.latitude), math.radians(p.longitude)
    return (math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat))


def calc_davison(
    first: Chart,
    first_place: GeoPoint,
    second: Chart,
    second_place: GeoPoint,
    location: DavisonLocation,
    settings: ChartSettings,
) -> tuple[float, GeoPoint, Chart]:
    """Mean moment, midpoint place and the ordinary chart cast there (ADR-0038)."""
    jd = (first.jd_ut + second.jd_ut) / 2.0
    place = geo_midpoint(first_place, second_place, location)
    return jd, place, calc_chart_jd(jd, place, settings)


def calc_composite(
    first: Chart,
    first_place: GeoPoint,
    second: Chart,
    second_place: GeoPoint,
    houses_method: CompositeHouses,
    settings: ChartSettings,
) -> Composite:
    """Midpoint composite (ADR-0038), with asteroids and stars as ``settings`` ask (ADR-0063)."""
    first_lon = {b.point: b.position.longitude for b in first.bodies}
    second_lon = {b.point: b.position.longitude for b in second.bodies}
    first_ang = {a.point: a.position.longitude for a in first.angles}
    second_ang = {a.point: a.position.longitude for a in second.angles}
    mc = midpoint(first_ang[ChartPoint.MC], second_ang[ChartPoint.MC])
    warnings: tuple[ChartWarning, ...] = ()

    if houses_method is CompositeHouses.DERIVED:
        jd = (first.jd_ut + second.jd_ut) / 2.0
        place = geo_midpoint(first_place, second_place, DavisonLocation.GREAT_CIRCLE)
        options = calc_options(settings, place)
        derived = engine.calc_houses_armc(
            engine.armc_of_mc(mc, jd, options), place.latitude, jd, settings.house_system, options
        )
        cusps = derived.cusps
        asc, mc, vertex = derived.ascendant, derived.mc, derived.vertex
        houses = HousesResult(
            requested_system=derived.requested_system,
            system=derived.system,
            cusps=tuple(zodiac_position(c) for c in cusps),
            armc=derived.armc,
        )
        warnings = tuple(ChartWarning(w.code, w.message) for w in derived.warnings)
    else:
        cusps = tuple(
            midpoint(a.longitude, b.longitude)
            for a, b in zip(first.houses.cusps, second.houses.cusps, strict=True)
        )
        asc = midpoint(first_ang[ChartPoint.ASCENDANT], second_ang[ChartPoint.ASCENDANT])
        vertex = midpoint(
            first.factors.vertex.position.longitude, second.factors.vertex.position.longitude
        )
        houses = HousesResult(
            requested_system=settings.house_system,
            system=first.houses.system
            if first.houses.system is second.houses.system
            else settings.house_system,
            cusps=tuple(zodiac_position(c) for c in cusps),
        )

    bodies: list[CompositeBody] = []
    for b in first.bodies:  # chart order; Chiron only when both charts have it
        if b.point is ChartPoint.SOUTH_NODE or b.point not in second_lon:
            continue
        lon = midpoint(first_lon[b.point], second_lon[b.point])
        pos = zodiac_position(lon)
        rating = dignities(b.point.value, pos.sign, settings.rulership)
        bodies.append(CompositeBody(b.point, pos, house_of(lon, cusps), rating))
        if b.point is ChartPoint.NORTH_NODE:
            south = lon + 180.0
            bodies.append(
                CompositeBody(ChartPoint.SOUTH_NODE, zodiac_position(south), house_of(south, cusps))
            )
    angles = (
        AngleResult(ChartPoint.ASCENDANT, zodiac_position(asc)),
        AngleResult(ChartPoint.MC, zodiac_position(mc)),
        AngleResult(ChartPoint.DESCENDANT, zodiac_position(asc + 180.0)),
        AngleResult(ChartPoint.IC, zodiac_position(mc + 180.0)),
    )
    # ADR-0018 points without the mirrors; composite points do not move.
    aspect_input = [
        aspect_point(b.point, b.position.longitude, 0.0)
        for b in bodies
        if b.point is not ChartPoint.SOUTH_NODE
    ] + [aspect_point(a.point, a.position.longitude, 0.0) for a in angles[:2]]
    stars: tuple[StarResult, ...] = ()
    if settings.fixed_stars:
        mean_jd = (first.jd_ut + second.jd_ut) / 2.0
        middle = geo_midpoint(first_place, second_place, DavisonLocation.GREAT_CIRCLE)
        points = [(b.point, b.position.longitude) for b in bodies] + [
            (a.point, a.position.longitude) for a in angles
        ]
        stars, star_warnings = star_contacts(
            mean_jd, calc_options(settings, middle), points, settings.star_orb
        )
        warnings += star_warnings
    if settings.declination_aspects:
        warnings += (DECLINATIONS_UNAVAILABLE,)
    aspects = chart_aspects(tuple(aspect_input), settings.aspects)
    patterns = find_patterns(
        pattern_points(
            [(b.point, b.position.longitude, b.house) for b in bodies],
            [(a.point, a.position.longitude) for a in angles],
            cusps,
        ),
        aspects,
        settings.patterns,
    )
    return Composite(
        bodies=tuple(bodies),
        angles=angles,
        houses=houses,
        aspects=aspects,
        aspect_patterns=patterns,
        fixed_stars=stars,
        warnings=warnings,
        factors=calc_factors(
            {b.point.value: b.position.longitude for b in bodies},
            asc,
            vertex,
            cusps,
            settings.fortune,
            None,
            settings.lots,
        ),
    )
