"""Zodiacal primary directions (ADR-0066).

A promissor (a body or the ecliptic point of one of its aspects) is carried by the diurnal
rotation to the place of a significator; the arc of rotation, in degrees of right ascension,
becomes years of life through a time key. Pure spherical astronomy over the natal chart: right
ascension and declination from the ecliptic coordinates and the chart's true obliquity, the
ARMC of its houses and the geographic latitude.

Both methods place a point by its hour angle ``H`` (ARMC minus right ascension; it grows with the
rotation). Placidus: the promissor must reach the same fraction of its own semi-arc that the
significator holds of its semi-arc. Regiomontanus: the promissor must reach the significator's
position circle, the great circle through the north and south points of the horizon. Direct:
the promissor is carried to the significator; converse: the significator is carried to the
promissor (the traditional meaning; see docs/llm/references/primary-directions.md).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from astroengine.domain.aspects import AspectType
from astroengine.domain.chart import Chart, ChartPoint, ChartWarning
from astroengine.domain.factors import LotName
from astroengine.domain.zodiac import normalize

YEAR_DAYS = 365.2422  # days of one year of life (ADR-0066)
NAIBOD = 0.98564733  # the Sun's mean daily motion, degrees: one year per Naibod degree
MIN_YEARS, MAX_YEARS, DEFAULT_YEARS = 1, 120, 90
PART_OF_FORTUNE = "part_of_fortune"  # a significator that is not a ChartPoint
_EPS = 1e-9
_MERIDIAN = 1e-6  # degrees: a target this close to the meridian is on it

DIRECTION_UNDEFINED = "direction_undefined"


class Method(StrEnum):
    PLACIDUS = "placidus"  # default: semi-arc
    REGIOMONTANUS = "regiomontanus"


class PromissorLatitude(StrEnum):
    ZERO = "zero"  # default: the promissor on the ecliptic
    BODY = "body"  # the body's own latitude for its conjunctions


class Motion(StrEnum):
    DIRECT = "direct"
    CONVERSE = "converse"


class Key(StrEnum):
    NAIBOD = "naibod"  # default
    PTOLEMY = "ptolemy"  # one degree, one year


@dataclass(frozen=True, slots=True)
class Direction:
    promissor: ChartPoint
    aspect: AspectType
    significator: str  # a ChartPoint value or ``part_of_fortune``
    motion: Motion
    arc: float  # degrees of right ascension, positive
    age: float  # years
    jd: float


@dataclass(frozen=True, slots=True)
class _Place:
    """A point on the sphere: right ascension, declination and hour angle (degrees)."""

    ra: float
    dec: float
    hour: float  # ARMC - RA, normalized


def equatorial(longitude: float, latitude: float, obliquity: float) -> tuple[float, float]:
    """Right ascension and declination of an ecliptic point (degrees)."""
    lam, beta, eps = map(math.radians, (longitude, latitude, obliquity))
    dec = math.asin(math.sin(beta) * math.cos(eps) + math.cos(beta) * math.sin(eps) * math.sin(lam))
    ra = math.atan2(math.sin(lam) * math.cos(eps) - math.tan(beta) * math.sin(eps), math.cos(lam))
    return normalize(math.degrees(ra)), math.degrees(dec)


def ascensional_difference(dec: float, geo_latitude: float) -> float | None:
    """asin(tan(latitude) tan(declination)), or None for a point that never rises or sets."""
    x = math.tan(math.radians(geo_latitude)) * math.tan(math.radians(dec))
    if abs(x) >= 1.0:
        return None
    return math.degrees(math.asin(x))


def _signed(angle: float) -> float:
    """``angle`` in (-180, 180]."""
    a = normalize(angle)
    return a - 360.0 if a > 180.0 else a


def _place(longitude: float, latitude: float, chart: Chart) -> _Place:
    ra, dec = equatorial(longitude, latitude, chart.obliquity)
    return _Place(ra, dec, normalize(chart.houses.armc - ra))


# --- Placidus ------------------------------------------------------------------------------


def _quadrant(hour: float, diurnal: float) -> float:
    """Placidian mundane position of a point at hour angle ``hour`` with diurnal semi-arc
    ``diurnal``: 0 rising, 90 culminating, 180 setting, 270 anticulminating."""
    nocturnal = 180.0 - diurnal
    h = _signed(hour)
    if -diurnal <= h <= 0.0:
        return 90.0 * (h + diurnal) / diurnal
    if 0.0 < h <= diurnal:
        return 90.0 + 90.0 * h / diurnal
    h = normalize(h)
    if diurnal < h <= 180.0:
        return 180.0 + 90.0 * (h - diurnal) / nocturnal
    return 270.0 + 90.0 * (h - 180.0) / nocturnal


def _hour_of(quadrant: float, diurnal: float) -> float:
    """The hour angle at which a point with this semi-arc reaches ``quadrant``."""
    nocturnal = 180.0 - diurnal
    q = normalize(quadrant)
    if q <= 90.0:
        return q / 90.0 * diurnal - diurnal
    if q <= 180.0:
        return (q - 90.0) / 90.0 * diurnal
    if q <= 270.0:
        return diurnal + (q - 180.0) / 90.0 * nocturnal
    return 180.0 + (q - 270.0) / 90.0 * nocturnal


def _placidus(moving: _Place, target: _Place, geo_latitude: float) -> float | None:
    """Rotation carrying ``moving`` to the proportional place of ``target``."""
    ad_m = ascensional_difference(moving.dec, geo_latitude)
    ad_t = ascensional_difference(target.dec, geo_latitude)
    on_meridian = _meridian(target.hour)
    if on_meridian is not None:  # the MC: a difference of right ascension, at any latitude
        return normalize(on_meridian - moving.hour)
    if ad_m is None or ad_t is None:
        return None
    quadrant = _quadrant(target.hour, 90.0 + ad_t)
    return normalize(_hour_of(quadrant, 90.0 + ad_m) - moving.hour)


def _meridian(hour: float) -> float | None:
    """0 or 180 when ``hour`` is on the meridian, else None."""
    for side in (0.0, 180.0):
        if abs(_signed(hour - side)) < _MERIDIAN:
            return side
    return None


# --- Regiomontanus -------------------------------------------------------------------------


def _vector(hour: float, dec: float) -> tuple[float, float, float]:
    """Unit vector: x to the upper meridian on the equator, z to the north celestial pole."""
    h, d = math.radians(hour), math.radians(dec)
    return (math.cos(d) * math.cos(h), -math.cos(d) * math.sin(h), math.sin(d))


def _cross(
    a: tuple[float, float, float], b: tuple[float, float, float]
) -> tuple[float, float, float]:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _regiomontanus(moving: _Place, target: _Place, geo_latitude: float) -> float | None:
    """Rotation carrying ``moving`` onto the half of ``target``'s position circle (through the
    horizon's north and south points) that holds ``target``."""
    phi = math.radians(geo_latitude)
    south = (math.sin(phi), 0.0, -math.cos(phi))  # the horizon's south point
    t = _vector(target.hour, target.dec)
    normal = _cross(south, t)
    r = math.hypot(normal[0], normal[1])
    if r < _EPS:
        return None
    d = math.radians(moving.dec)
    c = -normal[2] * math.tan(d) / r
    if abs(c) > 1.0:
        return None
    theta = math.atan2(normal[1], normal[0])
    for root in (math.acos(c), -math.acos(c)):
        hour = math.degrees(root - theta)
        v = _vector(hour, moving.dec)
        if _dot(_cross(south, v), normal) > 0.0:  # on the target's half of the circle
            return normalize(hour - moving.hour)
    return None


# --- directions ----------------------------------------------------------------------------


def _years(arc: float, key: Key) -> float:
    return arc if key is Key.PTOLEMY else arc / NAIBOD


def _aspect_offsets(aspect: AspectType) -> tuple[float, ...]:
    angle = aspect.angle
    return (angle,) if angle in (0.0, 180.0) else (angle, -angle)


def calc_directions(
    natal: Chart,
    geo_latitude: float,
    method: Method,
    promissor_latitude: PromissorLatitude,
    motions: Sequence[Motion],
    key: Key,
    promissors: Sequence[ChartPoint],
    significators: Sequence[str],
    aspects: Sequence[AspectType],
    years: float,
) -> tuple[tuple[Direction, ...], tuple[ChartWarning, ...]]:
    """Directions whose age is within ``years``, sorted by arc.

    ``natal`` must be a tropical chart of a real sky (its obliquity set). Significators are
    ChartPoint values (bodies, ``ascendant``, ``mc``) or ``part_of_fortune``, all taken on the
    ecliptic (zodiacal directions; this reproduces the published examples, see
    docs/llm/references/primary-directions.md).
    """
    bodies = {b.point: b for b in natal.bodies}
    angles = {a.point: a.position.longitude for a in natal.angles}
    fortune = next(x for x in natal.factors.lots if x.name is LotName.FORTUNE)
    rotate = _placidus if method is Method.PLACIDUS else _regiomontanus

    def significator_place(name: str) -> _Place | None:
        if name == PART_OF_FORTUNE:
            return _place(fortune.position.longitude, 0.0, natal)
        point = ChartPoint(name)
        if point in angles:
            return _place(angles[point], 0.0, natal)
        body = bodies.get(point)  # None: not computed (an asteroid out of range)
        return None if body is None else _place(body.position.longitude, 0.0, natal)

    found: list[Direction] = []
    undefined: set[str] = set()
    for promissor in promissors:
        body = bodies.get(promissor)
        if body is None:  # not computed (Chiron or an asteroid out of range)
            continue
        for significator in significators:
            if significator == promissor.value:
                continue
            target = significator_place(significator)
            if target is None:
                continue
            for aspect in aspects:
                for offset in _aspect_offsets(aspect):
                    latitude = (
                        body.latitude
                        if offset == 0.0
                        and aspect is AspectType.CONJUNCTION
                        and promissor_latitude is PromissorLatitude.BODY
                        else 0.0
                    )
                    point = _place(body.position.longitude + offset, latitude, natal)
                    for motion in motions:
                        moving, fixed = (
                            (point, target) if motion is Motion.DIRECT else (target, point)
                        )
                        arc = rotate(moving, fixed, geo_latitude)
                        if arc is None:
                            undefined.add(f"{promissor.value}-{significator}")
                            continue
                        age = _years(arc, key)
                        if age > years:
                            continue
                        found.append(
                            Direction(
                                promissor,
                                aspect,
                                significator,
                                motion,
                                arc,
                                age,
                                natal.jd_ut + age * YEAR_DAYS,
                            )
                        )
    warnings: tuple[ChartWarning, ...] = ()
    if undefined:
        warnings = (
            ChartWarning(
                DIRECTION_UNDEFINED,
                "some points never rise or set at this latitude; their directions are left out: "
                + ", ".join(sorted(undefined)),
            ),
        )
    found.sort(key=lambda d: (d.arc, d.promissor.value, d.significator))
    return tuple(found), warnings
