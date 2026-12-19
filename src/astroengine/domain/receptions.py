"""Mutual reception, antiscia and contra-antiscia (ADR-0074)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations

from astroengine.domain.chart import Chart, ChartPoint
from astroengine.domain.factors import EXALTATIONS, RULER_NAMES, Rulership
from astroengine.domain.zodiac import Sign, normalize, signed_delta

P = ChartPoint
PLANETS = (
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
ANGLES = (P.ASCENDANT, P.MC)
DEFAULT_ANTISCIA_ORB = 1.0
MIN_ANTISCIA_ORB = 0.1
MAX_ANTISCIA_ORB = 3.0


class ReceptionKind(StrEnum):
    DOMICILE = "domicile"
    EXALTATION = "exaltation"
    MIXED = "mixed"  # one by domicile, the other by exaltation


class AntisciaType(StrEnum):
    ANTISCION = "antiscion"  # across 0 Cancer - 0 Capricorn
    CONTRA_ANTISCION = "contra_antiscion"  # across 0 Aries - 0 Libra


@dataclass(frozen=True, slots=True)
class Reception:
    first: ChartPoint
    second: ChartPoint
    kind: ReceptionKind


@dataclass(frozen=True, slots=True)
class AntisciaContact:
    first: ChartPoint
    second: ChartPoint
    type: AntisciaType
    orb: float


def antiscion(longitude: float) -> float:
    return normalize(180.0 - longitude)


def contra_antiscion(longitude: float) -> float:
    return normalize(-longitude)


def find_receptions(signs: dict[ChartPoint, Sign], rulership: Rulership) -> tuple[Reception, ...]:
    """Pairs of planets in mutual reception, in ``PLANETS`` order; domiciles by ``rulership``."""
    rulers = RULER_NAMES[rulership]

    def by_domicile(guest: ChartPoint, host: ChartPoint) -> bool:
        return rulers[signs[guest]] == host.value

    def by_exaltation(guest: ChartPoint, host: ChartPoint) -> bool:
        return EXALTATIONS.get(host.value) is signs[guest]

    out: list[Reception] = []
    present = [p for p in PLANETS if p in signs]
    for a, b in combinations(present, 2):
        dom = by_domicile(a, b), by_domicile(b, a)
        exa = by_exaltation(a, b), by_exaltation(b, a)
        if all(dom):
            out.append(Reception(a, b, ReceptionKind.DOMICILE))
        if all(exa):
            out.append(Reception(a, b, ReceptionKind.EXALTATION))
        if (dom[0] and exa[1]) or (exa[0] and dom[1]):
            out.append(Reception(a, b, ReceptionKind.MIXED))
    return tuple(out)


def find_antiscia(longitudes: dict[ChartPoint, float], orb: float) -> tuple[AntisciaContact, ...]:
    """Points on another point's antiscion or contra-antiscion within ``orb``, by orb."""
    points = [p for p in (*PLANETS, *ANGLES) if p in longitudes]
    out: list[AntisciaContact] = []
    for a, b in combinations(points, 2):
        if a in ANGLES and b in ANGLES:
            continue
        for kind, reflect in (
            (AntisciaType.ANTISCION, antiscion),
            (AntisciaType.CONTRA_ANTISCION, contra_antiscion),
        ):
            distance = abs(signed_delta(reflect(longitudes[a]), longitudes[b]))
            if distance <= orb:
                out.append(AntisciaContact(a, b, kind, distance))
    out.sort(key=lambda c: c.orb)
    return tuple(out)


@dataclass(frozen=True, slots=True)
class ReceptionsAndAntiscia:
    receptions: tuple[Reception, ...]
    antiscia: tuple[AntisciaContact, ...]


def chart_receptions(chart: Chart, antiscia_orb: float | None) -> ReceptionsAndAntiscia:
    """Receptions of ``chart`` and, unless ``antiscia_orb`` is None, its antiscia."""
    signs = {b.point: b.position.sign for b in chart.bodies}
    longitudes = {b.point: b.position.longitude for b in chart.bodies}
    longitudes |= {a.point: a.position.longitude for a in chart.angles}
    receptions = find_receptions(signs, chart.settings.rulership)
    antiscia = () if antiscia_orb is None else find_antiscia(longitudes, antiscia_orb)
    return ReceptionsAndAntiscia(receptions, antiscia)
