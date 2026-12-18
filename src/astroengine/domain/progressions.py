"""Secondary, tertiary and minor progressions; solar arc directions (ADR-0034, ADR-0036)."""

from __future__ import annotations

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
    BodyResult,
    Chart,
    ChartPoint,
    ChartWarning,
    HousesResult,
    StarResult,
    aspect_points,
    asteroid_rule,
    calc_options,
    calc_points_obliquity,
    calc_star_positions,
    chart_body_points,
    chart_factors,
    chart_longitudes,
    declination_points,
    dignified,
    stars_touching,
)
from astroengine.domain.factors import Factors
from astroengine.domain.zodiac import house_of, normalize, zodiac_position
from astroengine.engine import Body, GeoPoint

TROPICAL_YEAR = 365.24219  # days (ADR-0036)
TROPICAL_MONTH = 27.321582  # days
NAIBOD_RATE = 0.98564733  # degrees of ARMC per year of life
PROGRESSION_ORB = 1.0  # default orb of every aspect type


class ProgressionMethod(StrEnum):
    SECONDARY = "secondary"  # default (ADR-0036)
    TERTIARY = "tertiary"
    MINOR = "minor"
    SOLAR_ARC = "solar_arc"


class ProgressedAngles(StrEnum):
    SOLAR_ARC = "solar_arc"  # default (ADR-0036)
    NAIBOD = "naibod"
    QUOTIDIAN = "quotidian"


@dataclass(frozen=True, slots=True)
class Progression:
    method: ProgressionMethod
    angles_method: ProgressedAngles | None  # None for solar arc directions
    progressed_jd: float | None  # None for solar arc directions
    years: float
    arc: float  # solar arc, degrees
    bodies: tuple[BodyResult, ...]  # house = natal house
    angles: tuple[AngleResult, ...]
    houses: HousesResult
    aspects: tuple[Aspect, ...]  # first = progressed point, second = natal point
    warnings: tuple[ChartWarning, ...]
    factors: Factors  # lots and Vertex in natal houses, like the bodies (ADR-0055)
    # ADR-0063, when requested: progressed body to natal body (not for solar arc), and the stars
    # (at their natal positions) conjunct a progressed point.
    declination_aspects: tuple[DeclinationAspect, ...] = ()
    star_contacts: tuple[StarResult, ...] = ()


def progressed_jd(method: ProgressionMethod, natal_jd: float, target_jd: float) -> float:
    """Progressed moment for ``method`` (solar arc uses the secondary one for its arc)."""
    elapsed = target_jd - natal_jd
    years = elapsed / TROPICAL_YEAR
    if method is ProgressionMethod.TERTIARY:
        return natal_jd + elapsed / TROPICAL_MONTH
    if method is ProgressionMethod.MINOR:
        return natal_jd + years * TROPICAL_MONTH
    return natal_jd + years


def calc_progressions(
    natal: Chart,
    place: GeoPoint,
    target_jd: float,
    method: ProgressionMethod,
    angles_method: ProgressedAngles,
    config: AspectConfig,
) -> Progression:
    """Progressed (or directed) chart for ``target_jd`` and its aspects to ``natal``.

    Raises ``engine.InvalidDateError`` when ``target_jd`` is before the birth.
    """
    if target_jd < natal.jd_ut:
        raise engine.InvalidDateError("the progression date is before the birth")
    settings = natal.settings
    options = calc_options(settings, place)
    years = (target_jd - natal.jd_ut) / TROPICAL_YEAR
    natal_cusps = tuple(c.longitude for c in natal.houses.cusps)

    # The solar arc: progressed Sun (secondary) minus natal Sun, for every method.
    secondary = natal.jd_ut + years
    sun_lon, sun_speed, _ = engine.calc_longitude(secondary, Body.SUN, options)
    natal_sun = next(b for b in natal.bodies if b.point is ChartPoint.SUN)
    arc = normalize(sun_lon - natal_sun.position.longitude)

    if method is ProgressionMethod.SOLAR_ARC:
        return _directed(natal, years, arc, sun_speed, natal_cusps, config, options)

    jd_p = progressed_jd(method, natal.jd_ut, target_jd)
    positions, warnings, obliquity = calc_points_obliquity(
        jd_p, chart_body_points(settings), options, settings
    )
    bodies: list[BodyResult] = []
    for point, pos in positions:
        bodies.append(_body(point, pos.longitude, pos.latitude, pos, natal_cusps, obliquity))
        if point is ChartPoint.NORTH_NODE:
            south = pos.longitude + 180.0
            bodies.append(
                _body(ChartPoint.SOUTH_NODE, south, -pos.latitude, pos, natal_cusps, obliquity)
            )

    if angles_method is ProgressedAngles.QUOTIDIAN:
        houses = engine.calc_houses(jd_p, place, settings.house_system, options)
        asc_speed, mc_speed = houses.ascendant_speed, houses.mc_speed
    else:
        if angles_method is ProgressedAngles.SOLAR_ARC:
            armc = engine.armc_of_mc(natal_mc(natal) + arc, jd_p, options)
        else:
            armc = normalize(natal.houses.armc + NAIBOD_RATE * years)
        houses = engine.calc_houses_armc(armc, place.latitude, jd_p, settings.house_system, options)
        # The angles advance at about the Sun's rate (ADR-0034): only the sign matters.
        asc_speed = mc_speed = sun_speed
    angles = _angles(houses.ascendant, houses.mc, asc_speed, mc_speed)
    chart_houses = HousesResult(
        requested_system=houses.requested_system,
        system=houses.system,
        cusps=tuple(zodiac_position(c) for c in houses.cusps),
        armc=houses.armc,
    )
    warnings += tuple(ChartWarning(w.code, w.message) for w in houses.warnings)
    rated = dignified(tuple(bodies), settings.rulership)
    factors = chart_factors(
        rated,
        houses.ascendant,
        houses.vertex,
        natal_cusps,
        settings,
        engine.moon_illumination(jd_p, options),
    )
    return _result(
        natal,
        method,
        angles_method,
        jd_p,
        years,
        arc,
        rated,
        angles,
        chart_houses,
        warnings,
        config,
        factors,
        options,
    )


def natal_mc(chart: Chart) -> float:
    return next(a for a in chart.angles if a.point is ChartPoint.MC).position.longitude


def _directed(
    natal: Chart,
    years: float,
    arc: float,
    sun_speed: float,
    natal_cusps: tuple[float, ...],
    config: AspectConfig,
    options: engine.CalcOptions,
) -> Progression:
    """Solar arc directions: every natal point advanced by ``arc`` (ADR-0036)."""
    bodies = dignified(
        tuple(
            BodyResult(
                point=b.point,
                position=zodiac_position(b.position.longitude + arc),
                latitude=b.latitude,
                distance_au=b.distance_au,
                speed_longitude=sun_speed,  # every directed point moves at the solar arc rate
                retrograde=False,
                house=house_of(b.position.longitude + arc, natal_cusps),
            )
            for b in natal.bodies
        ),
        natal.settings.rulership,
    )
    asc = next(a for a in natal.angles if a.point is ChartPoint.ASCENDANT).position.longitude
    # Directed points form no sky of their own: no illumination (ADR-0055).
    factors = chart_factors(
        bodies,
        asc + arc,
        natal.factors.vertex.position.longitude + arc,
        natal_cusps,
        natal.settings,
        None,
    )
    angles = _angles(asc + arc, natal_mc(natal) + arc, sun_speed, sun_speed)
    houses = HousesResult(
        requested_system=natal.houses.requested_system,
        system=natal.houses.system,
        cusps=tuple(zodiac_position(c.longitude + arc) for c in natal.houses.cusps),
        armc=natal.houses.armc,
    )
    return _result(
        natal,
        ProgressionMethod.SOLAR_ARC,
        None,
        None,
        years,
        arc,
        bodies,
        angles,
        houses,
        (),
        config,
        factors,
        options,
    )


def _body(
    point: ChartPoint,
    longitude: float,
    latitude: float,
    pos: engine.BodyPosition,
    natal_cusps: tuple[float, ...],
    obliquity: float,
) -> BodyResult:
    """A progressed body: a real sky, so with its declination (ADR-0063)."""
    declination = -pos.declination if point is ChartPoint.SOUTH_NODE else pos.declination
    return BodyResult(
        point=point,
        position=zodiac_position(longitude),
        latitude=latitude,
        distance_au=pos.distance_au,
        speed_longitude=pos.speed_longitude,
        retrograde=pos.retrograde,
        house=house_of(longitude, natal_cusps),
        declination=declination,
        out_of_bounds=abs(declination) > obliquity,
    )


def _angles(asc: float, mc: float, asc_speed: float, mc_speed: float) -> tuple[AngleResult, ...]:
    return (
        AngleResult(ChartPoint.ASCENDANT, zodiac_position(asc), asc_speed),
        AngleResult(ChartPoint.MC, zodiac_position(mc), mc_speed),
        AngleResult(ChartPoint.DESCENDANT, zodiac_position(asc + 180.0), asc_speed),
        AngleResult(ChartPoint.IC, zodiac_position(mc + 180.0), mc_speed),
    )


def _result(
    natal: Chart,
    method: ProgressionMethod,
    angles_method: ProgressedAngles | None,
    jd_p: float | None,
    years: float,
    arc: float,
    bodies: tuple[BodyResult, ...],
    angles: tuple[AngleResult, ...],
    houses: HousesResult,
    warnings: tuple[ChartWarning, ...],
    config: AspectConfig,
    factors: Factors,
    star_options: engine.CalcOptions,
) -> Progression:
    settings = natal.settings
    progressed = Chart(
        jd_ut=jd_p if jd_p is not None else natal.jd_ut,
        settings=settings,
        bodies=bodies,
        angles=angles,
        houses=houses,
        aspects=(),
        warnings=warnings,
        factors=factors,
    )
    aspects = asteroid_rule(
        find_cross_aspects(aspect_points(progressed), aspect_points(natal, fixed=True), config)
    )
    declination_aspects: tuple[DeclinationAspect, ...] = ()
    if settings.declination_aspects:
        if jd_p is None:
            warnings += (DECLINATIONS_UNAVAILABLE,)
        else:
            declination_aspects = find_cross_declination_aspects(
                declination_points(progressed),
                declination_points(natal),
                settings.declination_aspects,
                settings.declination_orb,
            )
    stars: tuple[StarResult, ...] = ()
    if settings.fixed_stars:
        # The stars where they were at birth: progressed points meet the natal sky.
        found, star_warnings = calc_star_positions(natal.jd_ut, star_options)
        stars = stars_touching(found, chart_longitudes(progressed), settings.star_orb)
        warnings += star_warnings
    return Progression(
        method=method,
        angles_method=angles_method,
        progressed_jd=jd_p,
        years=years,
        arc=arc,
        bodies=bodies,
        angles=angles,
        houses=houses,
        aspects=aspects,
        warnings=warnings,
        factors=factors,
        declination_aspects=declination_aspects,
        star_contacts=stars,
    )
