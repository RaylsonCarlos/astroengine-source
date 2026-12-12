"""Eclipses over a period, global or seen from a place (ADR-0040)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain.chart import ChartWarning
from astroengine.domain.errors import RangeTooLargeError
from astroengine.domain.zodiac import ZodiacPosition, zodiac_position
from astroengine.engine import Body, CalcOptions, GeoPoint

MAX_YEARS = 100
_YEAR = 365.25
_GAP = 1.0  # days to skip after an eclipse before searching the next one


class EclipseKind(StrEnum):
    SOLAR = "solar"
    LUNAR = "lunar"


type AnyEclipse = (
    engine.SolarEclipse | engine.LunarEclipse | engine.LocalSolarEclipse | engine.LocalLunarEclipse
)


@dataclass(frozen=True, slots=True)
class Eclipse:
    kind: EclipseKind
    details: AnyEclipse
    luminary: ZodiacPosition  # Sun (solar) or Moon (lunar) at maximum


def find_eclipses(
    start_jd: float,
    end_jd: float,
    kinds: frozenset[EclipseKind],
    place: GeoPoint | None,
    options: CalcOptions,
) -> tuple[tuple[Eclipse, ...], tuple[ChartWarning, ...]]:
    """Eclipses with maximum in [start_jd, end_jd], in time order (ADR-0040).

    With ``place`` only eclipses visible there, with local circumstances.
    """
    if end_jd - start_jd > MAX_YEARS * _YEAR:
        raise RangeTooLargeError(f"the period exceeds {MAX_YEARS} years")
    found: list[Eclipse] = []
    warnings: dict[str, ChartWarning] = {}
    for kind in (EclipseKind.SOLAR, EclipseKind.LUNAR):
        if kind not in kinds:
            continue
        luminary = Body.SUN if kind is EclipseKind.SOLAR else Body.MOON
        jd = start_jd
        while True:
            details = _next(kind, jd, place)
            if details.maximum > end_jd:
                break
            positions = engine.calc_positions(details.maximum, (luminary,), options)
            for w in positions.warnings:
                warnings.setdefault(w.code, ChartWarning(w.code, w.message))
            found.append(Eclipse(kind, details, zodiac_position(positions.bodies[0].longitude)))
            jd = details.maximum + _GAP
    found.sort(key=lambda e: e.details.maximum)
    return tuple(found), tuple(warnings.values())


def _next(kind: EclipseKind, jd: float, place: GeoPoint | None) -> AnyEclipse:
    if kind is EclipseKind.SOLAR:
        if place is None:
            return engine.next_solar_eclipse(jd)
        return engine.next_local_solar_eclipse(jd, place)
    if place is None:
        return engine.next_lunar_eclipse(jd)
    return engine.next_local_lunar_eclipse(jd, place)
