"""Astrocartography: where each body was on an angle at an instant (ADR-0086)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain.chart import ChartPoint, ChartWarning
from astroengine.engine import Body, GeoPoint

P = ChartPoint
EARTH_RADIUS_KM = 6371.0
DEFAULT_BODIES = (
    P.SUN,
    P.MOON,
    P.MERCURY,
    P.VENUS,
    P.MARS,
    P.JUPITER,
    P.SATURN,
    P.URANUS,
    P.NEPTUNE,
    P.PLUTO,
)
BODIES = (*DEFAULT_BODIES, P.NORTH_NODE, P.CHIRON)
_ENGINE_BODY = {p: Body(p.value) for p in DEFAULT_BODIES} | {
    P.NORTH_NODE: Body.TRUE_NODE,
    P.CHIRON: Body.CHIRON,
}
_NEAR_STEP = 0.1  # degrees of latitude between the points measured for `nearby`


class LineAngle(StrEnum):
    ASC = "asc"
    DSC = "dsc"
    MC = "mc"
    IC = "ic"


@dataclass(frozen=True, slots=True)
class Line:
    point: ChartPoint
    angle: LineAngle
    points: tuple[tuple[float, float], ...]  # (latitude, longitude), by latitude


@dataclass(frozen=True, slots=True)
class NearLine:
    point: ChartPoint
    angle: LineAngle
    distance_km: float


def wrap180(lon: float) -> float:
    """``lon`` in (-180, 180]."""
    x = (lon + 180.0) % 360.0 - 180.0
    return 180.0 if x == -180.0 else x


def _grid(max_latitude: float, step: float) -> list[float]:
    n = round(2 * max_latitude / step)
    return [-max_latitude + i * step for i in range(n + 1)]


def _lines_for(
    point: ChartPoint, ra: float, dec: float, theta: float, lats: Sequence[float]
) -> tuple[Line, ...]:
    mc = wrap180(ra - theta)
    ic = wrap180(mc + 180.0)
    asc: list[tuple[float, float]] = []
    dsc: list[tuple[float, float]] = []
    tan_dec = math.tan(math.radians(dec))
    for lat in lats:
        x = -math.tan(math.radians(lat)) * tan_dec
        if abs(x) > 1.0:
            continue  # the body never rises or never sets at this latitude
        h = math.degrees(math.acos(x))
        asc.append((lat, wrap180(ra - h - theta)))
        dsc.append((lat, wrap180(ra + h - theta)))
    return (
        Line(point, LineAngle.ASC, tuple(asc)),
        Line(point, LineAngle.DSC, tuple(dsc)),
        Line(point, LineAngle.MC, tuple((lat, mc) for lat in lats)),
        Line(point, LineAngle.IC, tuple((lat, ic) for lat in lats)),
    )


def calc_lines(
    jd_ut: float, points: Sequence[ChartPoint], max_latitude: float, step: float
) -> tuple[tuple[Line, ...], tuple[ChartWarning, ...]]:
    """The four lines of each body; MC and IC as meridians sampled like the others."""
    theta = engine.sidereal_time(jd_ut)
    lines: list[Line] = []
    moshier = False
    for p in points:
        ra, dec, mode = engine.calc_equatorial(jd_ut, _ENGINE_BODY[p])
        moshier = moshier or mode is engine.EphemerisMode.MOSHIER
        lines.extend(_lines_for(p, ra, dec, theta, _grid(max_latitude, step)))
    warnings = (
        (
            ChartWarning(
                "moshier_fallback",
                "Swiss Ephemeris data files unavailable; used the lower-precision Moshier "
                "ephemeris.",
            ),
        )
        if moshier
        else ()
    )
    return tuple(lines), warnings


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance (haversine, spherical Earth)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def nearby(
    jd_ut: float,
    points: Sequence[ChartPoint],
    place: GeoPoint,
    max_latitude: float,
    max_km: float,
) -> tuple[NearLine, ...]:
    """Lines within ``max_km`` of ``place``, nearest first; measured on lines sampled every
    0.1 degree of latitude."""
    fine, _ = calc_lines(jd_ut, points, max_latitude, _NEAR_STEP)
    out: list[NearLine] = []
    for line in fine:
        if not line.points:
            continue
        d = min(distance_km(place.latitude, place.longitude, lat, lon) for lat, lon in line.points)
        if d <= max_km:
            out.append(NearLine(line.point, line.angle, d))
    return tuple(sorted(out, key=lambda x: x.distance_km))
