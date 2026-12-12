"""Solar and lunar eclipse searches, global and local (ADR-0040).

Times are Julian Days (UT); a phase that does not occur (or, locally, is not visible) is ``None``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import swisseph as swe

from astroengine.engine.core import EngineError, engine_lock
from astroengine.engine.options import GeoPoint

_NO_SAROS = -99999999


class EclipseError(EngineError):
    """An eclipse search failed."""


class EclipseType(StrEnum):
    TOTAL = "total"
    ANNULAR = "annular"
    HYBRID = "hybrid"  # annular-total
    PARTIAL = "partial"
    PENUMBRAL = "penumbral"


@dataclass(frozen=True, slots=True)
class Saros:
    series: int
    member: int


@dataclass(frozen=True, slots=True)
class SolarEclipse:
    """Global circumstances: ``magnitude`` (NASA) at the point of greatest eclipse."""

    type: EclipseType
    central: bool
    maximum: float
    begin: float | None
    end: float | None
    totality_begin: float | None  # total, annular or hybrid phase anywhere on Earth
    totality_end: float | None
    magnitude: float
    saros: Saros | None


@dataclass(frozen=True, slots=True)
class LunarEclipse:
    type: EclipseType
    maximum: float
    penumbral_begin: float | None
    partial_begin: float | None
    totality_begin: float | None
    totality_end: float | None
    partial_end: float | None
    penumbral_end: float | None
    umbral_magnitude: float
    penumbral_magnitude: float
    saros: Saros | None


@dataclass(frozen=True, slots=True)
class LocalSolarEclipse:
    """Circumstances at one place; contacts not visible there are ``None``."""

    type: EclipseType
    maximum: float
    first_contact: float | None
    second_contact: float | None
    third_contact: float | None
    fourth_contact: float | None
    magnitude: float  # NASA
    obscuration: float  # fraction of the solar disc covered
    altitude: float  # apparent altitude of the Sun at maximum, degrees
    visible_at_maximum: bool
    saros: Saros | None


@dataclass(frozen=True, slots=True)
class LocalLunarEclipse:
    type: EclipseType
    maximum: float
    penumbral_begin: float | None
    partial_begin: float | None
    totality_begin: float | None
    totality_end: float | None
    partial_end: float | None
    penumbral_end: float | None
    moonrise: float | None  # when the Moon rises during the eclipse
    moonset: float | None
    umbral_magnitude: float
    penumbral_magnitude: float
    altitude: float  # apparent altitude of the Moon at maximum, degrees
    visible_at_maximum: bool
    saros: Saros | None


def _t(value: float) -> float | None:
    return value if value > 0.0 else None


def _visible(value: float, flags: int, bit: int) -> float | None:
    return _t(value) if flags & bit else None


def _saros(attr: tuple[float, ...]) -> Saros | None:
    series, member = int(attr[9]), int(attr[10])
    return None if _NO_SAROS in (series, member) else Saros(series, member)


def _solar_type(flags: int) -> EclipseType:
    if flags & swe.ECL_ANNULAR_TOTAL:
        return EclipseType.HYBRID
    if flags & swe.ECL_TOTAL:
        return EclipseType.TOTAL
    if flags & swe.ECL_ANNULAR:
        return EclipseType.ANNULAR
    return EclipseType.PARTIAL


def _lunar_type(flags: int) -> EclipseType:
    if flags & swe.ECL_TOTAL:
        return EclipseType.TOTAL
    if flags & swe.ECL_PARTIAL:
        return EclipseType.PARTIAL
    return EclipseType.PENUMBRAL


def _geopos(place: GeoPoint) -> tuple[float, float, float]:
    return (place.longitude, place.latitude, place.altitude_m)


def next_solar_eclipse(jd_start: float) -> SolarEclipse:
    """First solar eclipse anywhere on Earth with maximum after ``jd_start``."""
    with engine_lock():
        try:
            flags, tret = swe.sol_eclipse_when_glob(jd_start, swe.FLG_SWIEPH)
            _, _, attr = swe.sol_eclipse_where(tret[0], swe.FLG_SWIEPH)
        except swe.Error as exc:
            raise EclipseError(str(exc)) from exc
    return SolarEclipse(
        type=_solar_type(flags),
        central=bool(flags & swe.ECL_CENTRAL),
        maximum=tret[0],
        begin=_t(tret[2]),
        end=_t(tret[3]),
        totality_begin=_t(tret[4]),
        totality_end=_t(tret[5]),
        magnitude=attr[8],
        saros=_saros(attr),
    )


def next_lunar_eclipse(jd_start: float) -> LunarEclipse:
    """First lunar eclipse with maximum after ``jd_start`` (phase times are worldwide)."""
    with engine_lock():
        try:
            flags, tret = swe.lun_eclipse_when(jd_start, swe.FLG_SWIEPH)
            _, attr = swe.lun_eclipse_how(tret[0], (0.0, 0.0, 0.0), swe.FLG_SWIEPH)
        except swe.Error as exc:
            raise EclipseError(str(exc)) from exc
    return LunarEclipse(
        type=_lunar_type(flags),
        maximum=tret[0],
        penumbral_begin=_t(tret[6]),
        partial_begin=_t(tret[2]),
        totality_begin=_t(tret[4]),
        totality_end=_t(tret[5]),
        partial_end=_t(tret[3]),
        penumbral_end=_t(tret[7]),
        umbral_magnitude=attr[0],
        penumbral_magnitude=attr[1],
        saros=_saros(attr),
    )


def next_local_solar_eclipse(jd_start: float, place: GeoPoint) -> LocalSolarEclipse:
    """First solar eclipse visible at ``place`` with maximum after ``jd_start``."""
    with engine_lock():
        try:
            flags, tret, attr = swe.sol_eclipse_when_loc(jd_start, _geopos(place), swe.FLG_SWIEPH)
        except swe.Error as exc:
            raise EclipseError(str(exc)) from exc
    return LocalSolarEclipse(
        type=_solar_type(flags),
        maximum=tret[0],
        # SE gives contact times even below the horizon; the flags say which ones are visible.
        first_contact=_visible(tret[1], flags, swe.ECL_1ST_VISIBLE),
        second_contact=_visible(tret[2], flags, swe.ECL_2ND_VISIBLE),
        third_contact=_visible(tret[3], flags, swe.ECL_3RD_VISIBLE),
        fourth_contact=_visible(tret[4], flags, swe.ECL_4TH_VISIBLE),
        magnitude=attr[8],
        # In a total eclipse SE returns the ratio of disc areas (> 1); the Sun is fully covered.
        obscuration=min(attr[2], 1.0),
        altitude=attr[6],
        visible_at_maximum=bool(flags & swe.ECL_MAX_VISIBLE),
        saros=_saros(attr),
    )


def next_local_lunar_eclipse(jd_start: float, place: GeoPoint) -> LocalLunarEclipse:
    """First lunar eclipse visible at ``place`` with maximum after ``jd_start``."""
    with engine_lock():
        try:
            flags, tret, attr = swe.lun_eclipse_when_loc(jd_start, _geopos(place), swe.FLG_SWIEPH)
        except swe.Error as exc:
            raise EclipseError(str(exc)) from exc
    return LocalLunarEclipse(
        type=_lunar_type(flags),
        maximum=tret[0],
        penumbral_begin=_t(tret[6]),
        partial_begin=_t(tret[2]),
        totality_begin=_t(tret[4]),
        totality_end=_t(tret[5]),
        partial_end=_t(tret[3]),
        penumbral_end=_t(tret[7]),
        moonrise=_t(tret[8]),
        moonset=_t(tret[9]),
        umbral_magnitude=attr[0],
        penumbral_magnitude=attr[1],
        altitude=attr[6],
        visible_at_maximum=bool(flags & swe.ECL_MAX_VISIBLE),
        saros=_saros(attr),
    )
