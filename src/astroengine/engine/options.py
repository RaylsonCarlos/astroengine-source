"""Calculation options that change Swiss Ephemeris global state (zodiac, observer).

Public enum values are API strings; the mapping to Swiss Ephemeris constants lives here only
(ADR-0006). ``apply()`` mutates library state and must be called inside ``engine_lock()``.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import swisseph as swe


class Zodiac(StrEnum):
    TROPICAL = "tropical"  # default (ADR-0006)
    SIDEREAL = "sidereal"


class Ayanamsa(StrEnum):
    """Every predefined Swiss Ephemeris sidereal mode (``SIDM_*``, except ``SIDM_USER``)."""

    FAGAN_BRADLEY = "fagan_bradley"
    LAHIRI = "lahiri"  # default when zodiac is sidereal (ADR-0006)
    DELUCE = "deluce"
    RAMAN = "raman"
    USHASHASHI = "ushashashi"
    KRISHNAMURTI = "krishnamurti"
    DJWHAL_KHUL = "djwhal_khul"
    YUKTESHWAR = "yukteshwar"
    JN_BHASIN = "jn_bhasin"
    BABYL_KUGLER1 = "babyl_kugler1"
    BABYL_KUGLER2 = "babyl_kugler2"
    BABYL_KUGLER3 = "babyl_kugler3"
    BABYL_HUBER = "babyl_huber"
    BABYL_ETPSC = "babyl_etpsc"
    ALDEBARAN_15TAU = "aldebaran_15tau"
    HIPPARCHOS = "hipparchos"
    SASSANIAN = "sassanian"
    GALCENT_0SAG = "galcent_0sag"
    J2000 = "j2000"
    J1900 = "j1900"
    B1950 = "b1950"
    SURYASIDDHANTA = "suryasiddhanta"
    SURYASIDDHANTA_MSUN = "suryasiddhanta_msun"
    ARYABHATA = "aryabhata"
    ARYABHATA_MSUN = "aryabhata_msun"
    SS_REVATI = "ss_revati"
    SS_CITRA = "ss_citra"
    TRUE_CITRA = "true_citra"
    TRUE_REVATI = "true_revati"
    TRUE_PUSHYA = "true_pushya"
    GALCENT_RGILBRAND = "galcent_rgilbrand"
    GALEQU_IAU1958 = "galequ_iau1958"
    GALEQU_TRUE = "galequ_true"
    GALEQU_MULA = "galequ_mula"
    GALALIGN_MARDYKS = "galalign_mardyks"
    TRUE_MULA = "true_mula"
    GALCENT_MULA_WILHELM = "galcent_mula_wilhelm"
    ARYABHATA_522 = "aryabhata_522"
    BABYL_BRITTON = "babyl_britton"
    TRUE_SHEORAN = "true_sheoran"
    GALCENT_COCHRANE = "galcent_cochrane"
    GALEQU_FIORENZA = "galequ_fiorenza"
    VALENS_MOON = "valens_moon"
    LAHIRI_1940 = "lahiri_1940"
    LAHIRI_VP285 = "lahiri_vp285"
    KRISHNAMURTI_VP291 = "krishnamurti_vp291"
    LAHIRI_ICRC = "lahiri_icrc"

    @property
    def sid_mode(self) -> int:
        return int(getattr(swe, f"SIDM_{self.name}"))


@dataclass(frozen=True, slots=True)
class GeoPoint:
    """Observer on the Earth's surface. East longitude and north latitude are positive."""

    latitude: float
    longitude: float
    altitude_m: float = 0.0

    def __post_init__(self) -> None:
        if not -90.0 <= self.latitude <= 90.0:
            raise ValueError(f"latitude out of range: {self.latitude}")
        if not -180.0 <= self.longitude <= 180.0:
            raise ValueError(f"longitude out of range: {self.longitude}")


@dataclass(frozen=True, slots=True)
class CalcOptions:
    """Options shared by body and house calculations.

    ``topocentric=None`` means geocentric positions (default, ADR-0006). ``ayanamsa`` is only used
    when ``zodiac`` is sidereal.
    """

    zodiac: Zodiac = Zodiac.TROPICAL
    ayanamsa: Ayanamsa = Ayanamsa.LAHIRI
    topocentric: GeoPoint | None = None


def apply(options: CalcOptions) -> int:
    """Set library state for ``options`` and return the extra calculation flags.

    Must run inside ``engine_lock()``, in the same critical section as the calculation.
    """
    flags = 0
    if options.zodiac is Zodiac.SIDEREAL:
        swe.set_sid_mode(options.ayanamsa.sid_mode, 0.0, 0.0)
        flags |= swe.FLG_SIDEREAL
    if options.topocentric is not None:
        t = options.topocentric
        swe.set_topo(t.longitude, t.latitude, t.altitude_m)
        flags |= swe.FLG_TOPOCTR
    return flags
