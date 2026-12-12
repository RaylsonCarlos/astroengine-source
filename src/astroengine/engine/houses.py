"""House cusps and angles, with the polar fallback of ADR-0006."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import swisseph as swe

from astroengine.engine.core import EngineError, EngineWarning, engine_lock
from astroengine.engine.options import CalcOptions, GeoPoint, apply


class HouseSystem(StrEnum):
    """Swiss Ephemeris house systems with 12 houses.

    Excluded: Gauquelin sectors (``G``, 36 sectors, not houses) and the aliases ``E`` (= ``A``)
    and ``i`` (Sunshine variant).
    """

    PLACIDUS = "placidus"  # default (ADR-0006)
    KOCH = "koch"
    PORPHYRY = "porphyry"
    REGIOMONTANUS = "regiomontanus"
    CAMPANUS = "campanus"
    EQUAL = "equal"  # from the Ascendant
    EQUAL_MC = "equal_mc"
    EQUAL_ARIES = "equal_aries"  # whole sign with Aries = house 1
    WHOLE_SIGN = "whole_sign"
    VEHLOW = "vehlow"
    ALCABITIUS = "alcabitius"
    MORINUS = "morinus"
    TOPOCENTRIC = "topocentric"  # Polich-Page
    MERIDIAN = "meridian"  # axial rotation
    HORIZON = "horizon"  # azimuthal
    CARTER = "carter"  # poli-equatorial
    KRUSINSKI = "krusinski"  # Krusinski-Pisa-Goelzer
    PULLEN_SD = "pullen_sd"  # sinusoidal delta
    PULLEN_SR = "pullen_sr"  # sinusoidal ratio
    SRIPATI = "sripati"
    SUNSHINE = "sunshine"
    SAVARD_A = "savard_a"
    APC = "apc"

    @property
    def hsys(self) -> bytes:
        return _HSYS[self]


_HSYS: dict[HouseSystem, bytes] = {
    HouseSystem.PLACIDUS: b"P",
    HouseSystem.KOCH: b"K",
    HouseSystem.PORPHYRY: b"O",
    HouseSystem.REGIOMONTANUS: b"R",
    HouseSystem.CAMPANUS: b"C",
    HouseSystem.EQUAL: b"A",
    HouseSystem.EQUAL_MC: b"D",
    HouseSystem.EQUAL_ARIES: b"N",
    HouseSystem.WHOLE_SIGN: b"W",
    HouseSystem.VEHLOW: b"V",
    HouseSystem.ALCABITIUS: b"B",
    HouseSystem.MORINUS: b"M",
    HouseSystem.TOPOCENTRIC: b"T",
    HouseSystem.MERIDIAN: b"X",
    HouseSystem.HORIZON: b"H",
    HouseSystem.CARTER: b"F",
    HouseSystem.KRUSINSKI: b"U",
    HouseSystem.PULLEN_SD: b"L",
    HouseSystem.PULLEN_SR: b"Q",
    HouseSystem.SRIPATI: b"S",
    HouseSystem.SUNSHINE: b"I",
    HouseSystem.SAVARD_A: b"J",
    HouseSystem.APC: b"Y",
}

FALLBACK_SYSTEM = HouseSystem.PORPHYRY  # ADR-0006


class HouseCalculationError(EngineError):
    """Houses could not be computed even with the fallback system."""


@dataclass(frozen=True, slots=True)
class Houses:
    """Cusps 1-12 and angles, ecliptic longitudes in degrees [0, 360).

    ``system`` is the system actually used; it differs from ``requested_system`` only after a
    fallback, which is also reported in ``warnings``.
    """

    requested_system: HouseSystem
    system: HouseSystem
    cusps: tuple[float, ...]  # 12 values, cusps[0] is house 1
    ascendant: float
    mc: float
    armc: float  # sidereal time as an angle (right ascension of the MC)
    vertex: float
    equatorial_ascendant: float
    ascendant_speed: float  # degrees/day, from swe_houses_ex2 (aspect motion, ADR-0018)
    mc_speed: float
    warnings: tuple[EngineWarning, ...]


def calc_houses(
    jd_ut: float,
    place: GeoPoint,
    system: HouseSystem = HouseSystem.PLACIDUS,
    options: CalcOptions | None = None,
) -> Houses:
    """Compute houses for ``place`` at Julian Day ``jd_ut`` (UT).

    Placidus and Koch are undefined inside the polar circles; pyswisseph raises there (the C
    library would silently return Porphyry). Any such failure falls back to Porphyry with a
    ``house_system_fallback`` warning, never an error (ADR-0006).
    """
    options = options or CalcOptions()
    with engine_lock():
        flags = apply(options) & swe.FLG_SIDEREAL  # topocentric does not affect houses
        return _with_fallback(
            system,
            place.latitude,
            lambda hsys: swe.houses_ex2(jd_ut, place.latitude, place.longitude, hsys, flags),
        )


def calc_houses_armc(
    armc: float,
    latitude: float,
    jd_ut: float,
    system: HouseSystem = HouseSystem.PLACIDUS,
    options: CalcOptions | None = None,
) -> Houses:
    """Houses for a given ARMC at ``latitude`` (progressed and composite angles, ADR-0036/0038).

    Uses the true obliquity at ``jd_ut``; in the sidereal zodiac the ayanamsa at ``jd_ut`` is
    subtracted, which is what ``swe_houses_ex2`` does with ``SEFLG_SIDEREAL``. Same polar fallback
    as ``calc_houses``. Speeds are per day of ARMC motion at the sidereal rate.
    """
    options = options or CalcOptions()
    with engine_lock():
        flags = apply(options) & swe.FLG_SIDEREAL
        eps = _obliquity(jd_ut)
        shift = swe.get_ayanamsa_ex_ut(jd_ut, flags)[1] if flags else 0.0

        def compute(hsys: bytes) -> tuple[Any, Any, Any, Any]:
            cusps, ascmc, cusp_speeds, ascmc_speeds = swe.houses_armc_ex2(armc, latitude, eps, hsys)
            cusps = tuple(c - shift for c in cusps)
            ascmc = tuple(v if i == 2 else v - shift for i, v in enumerate(ascmc))  # 2: ARMC
            return cusps, ascmc, cusp_speeds, ascmc_speeds

        return _with_fallback(system, latitude, compute)


def armc_of_mc(mc: float, jd_ut: float, options: CalcOptions | None = None) -> float:
    """ARMC (right ascension of the MC) for an MC ecliptic longitude, at ``jd_ut``'s obliquity.

    ``mc`` is in the zodiac of ``options``: in the sidereal zodiac the ayanamsa is added back
    first, since right ascension is measured from the tropical equinox.
    """
    options = options or CalcOptions()
    with engine_lock():
        flags = apply(options) & swe.FLG_SIDEREAL
        eps = _obliquity(jd_ut)
        tropical = mc + (swe.get_ayanamsa_ex_ut(jd_ut, flags)[1] if flags else 0.0)
    lam, e = math.radians(tropical), math.radians(eps)
    return math.degrees(math.atan2(math.sin(lam) * math.cos(e), math.cos(lam))) % 360.0


def _obliquity(jd_ut: float) -> float:
    """True obliquity of the ecliptic, the one ``swe_houses_ex2`` uses. Call under the lock."""
    return float(swe.calc_ut(jd_ut, swe.ECL_NUT)[0][0])


def _with_fallback(
    system: HouseSystem,
    latitude: float,
    compute: Callable[[bytes], tuple[Any, Any, Any, Any]],
) -> Houses:
    used = system
    warnings: tuple[EngineWarning, ...] = ()
    try:
        cusps, ascmc, _, ascmc_speed = compute(system.hsys)
    except swe.Error as exc:
        if system is FALLBACK_SYSTEM:
            raise HouseCalculationError(str(exc)) from exc
        try:
            cusps, ascmc, _, ascmc_speed = compute(FALLBACK_SYSTEM.hsys)
        except swe.Error as exc2:
            raise HouseCalculationError(str(exc2)) from exc2
        used = FALLBACK_SYSTEM
        warnings = (
            EngineWarning(
                code="house_system_fallback",
                message=(
                    f"House system '{system.value}' is undefined at latitude "
                    f"{latitude:g}; used '{used.value}' instead."
                ),
            ),
        )
    if len(cusps) != 12:
        raise HouseCalculationError(f"expected 12 cusps, got {len(cusps)}")
    return Houses(
        requested_system=system,
        system=used,
        cusps=tuple(c % 360.0 for c in cusps),
        ascendant=ascmc[0] % 360.0,
        mc=ascmc[1] % 360.0,
        armc=ascmc[2] % 360.0,
        vertex=ascmc[3] % 360.0,
        equatorial_ascendant=ascmc[4] % 360.0,
        ascendant_speed=ascmc_speed[0],
        mc_speed=ascmc_speed[1],
        warnings=warnings,
    )
