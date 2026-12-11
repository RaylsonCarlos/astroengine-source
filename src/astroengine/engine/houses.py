"""House cusps and angles, with the polar fallback of ADR-0006."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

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
    used = system
    warnings: tuple[EngineWarning, ...] = ()
    with engine_lock():
        flags = apply(options) & swe.FLG_SIDEREAL  # topocentric does not affect houses
        try:
            cusps, ascmc, _, ascmc_speed = swe.houses_ex2(
                jd_ut, place.latitude, place.longitude, system.hsys, flags
            )
        except swe.Error as exc:
            if system is FALLBACK_SYSTEM:
                raise HouseCalculationError(str(exc)) from exc
            try:
                cusps, ascmc, _, ascmc_speed = swe.houses_ex2(
                    jd_ut, place.latitude, place.longitude, FALLBACK_SYSTEM.hsys, flags
                )
            except swe.Error as exc2:
                raise HouseCalculationError(str(exc2)) from exc2
            used = FALLBACK_SYSTEM
            warnings = (
                EngineWarning(
                    code="house_system_fallback",
                    message=(
                        f"House system '{system.value}' is undefined at latitude "
                        f"{place.latitude:g}; used '{used.value}' instead."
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
