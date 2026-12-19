"""Heliocentric positions and the draconic chart (ADR-0087)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain.aspects import Aspect, AspectConfig, AspectPoint, find_aspects
from astroengine.domain.chart import Chart, ChartPoint, ChartWarning
from astroengine.domain.zodiac import ZodiacPosition, signed_delta, zodiac_position
from astroengine.engine import CalcOptions

MAX_CONTACT_ORB = 3.0
DEFAULT_CONTACT_ORB = 1.0


class HelioPlanet(StrEnum):
    MERCURY = "mercury"
    VENUS = "venus"
    EARTH = "earth"
    MARS = "mars"
    JUPITER = "jupiter"
    SATURN = "saturn"
    URANUS = "uranus"
    NEPTUNE = "neptune"
    PLUTO = "pluto"


@dataclass(frozen=True, slots=True)
class HelioBody:
    planet: HelioPlanet
    position: ZodiacPosition
    latitude: float
    distance_au: float
    speed_longitude: float


@dataclass(frozen=True, slots=True)
class Heliocentric:
    bodies: tuple[HelioBody, ...]
    aspects: tuple[Aspect, ...]
    warnings: tuple[ChartWarning, ...]


def heliocentric(jd_ut: float, options: CalcOptions, config: AspectConfig) -> Heliocentric:
    found = engine.calc_heliocentric(jd_ut, options)
    bodies = tuple(
        HelioBody(
            HelioPlanet(p.name),
            zodiac_position(p.longitude),
            p.latitude,
            p.distance_au,
            p.speed_longitude,
        )
        for p in found
    )
    points = [AspectPoint(b.planet.value, b.position.longitude, b.speed_longitude) for b in bodies]
    moshier = any(p.ephemeris is engine.EphemerisMode.MOSHIER for p in found)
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
    return Heliocentric(bodies, find_aspects(points, config), warnings)


class DraconicKind(StrEnum):
    BODY = "body"
    ANGLE = "angle"
    CUSP = "cusp"
    LOT = "lot"


@dataclass(frozen=True, slots=True)
class DraconicPoint:
    name: str  # a ChartPoint, a lot name or "cusp_N"
    kind: DraconicKind
    position: ZodiacPosition  # draconic
    natal_longitude: float


@dataclass(frozen=True, slots=True)
class Contact:
    draconic: str
    natal: str
    aspect: str  # conjunction or opposition
    orb: float


@dataclass(frozen=True, slots=True)
class Draconic:
    node_longitude: float
    points: tuple[DraconicPoint, ...]
    contacts: tuple[Contact, ...]


def draconic(chart: Chart, orb: float) -> Draconic:
    """Every longitude of ``chart`` minus the north node's, and the draconic points conjunct
    or opposite a natal body or angle within ``orb``."""
    node = next(b for b in chart.bodies if b.point is ChartPoint.NORTH_NODE).position.longitude
    natal: list[tuple[str, DraconicKind, float]] = [
        *((b.point.value, DraconicKind.BODY, b.position.longitude) for b in chart.bodies),
        *((a.point.value, DraconicKind.ANGLE, a.position.longitude) for a in chart.angles),
        *(
            (f"cusp_{i}", DraconicKind.CUSP, c.longitude)
            for i, c in enumerate(chart.houses.cusps, start=1)
        ),
        *((x.name.value, DraconicKind.LOT, x.position.longitude) for x in chart.factors.lots),
    ]
    points = tuple(
        DraconicPoint(name, kind, zodiac_position(lon - node), lon) for name, kind, lon in natal
    )
    targets = [(n, lon) for n, k, lon in natal if k in (DraconicKind.BODY, DraconicKind.ANGLE)]
    contacts: list[Contact] = []
    for p in points:
        if p.kind not in (DraconicKind.BODY, DraconicKind.ANGLE):
            continue
        for name, lon in targets:
            d = abs(signed_delta(p.position.longitude, lon))
            if d <= orb:
                contacts.append(Contact(p.name, name, "conjunction", d))
            elif 180.0 - d <= orb:
                contacts.append(Contact(p.name, name, "opposition", 180.0 - d))
    contacts.sort(key=lambda c: c.orb)
    return Draconic(node, points, tuple(contacts))
