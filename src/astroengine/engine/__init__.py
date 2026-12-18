"""Swiss Ephemeris adapter.

This package is the ONLY place allowed to import ``swisseph`` (ADR-0003). Everything else talks
to the engine through the names exported here.
"""

from astroengine.engine.bodies import (
    Body,
    BodyPosition,
    BodyUnavailableError,
    Positions,
    calc_declination,
    calc_longitude,
    calc_positions,
    moon_illumination,
)
from astroengine.engine.core import (
    EngineError,
    EngineInfo,
    EngineWarning,
    EphemerisMode,
    configure,
    engine_lock,
    info,
)
from astroengine.engine.crossings import CrossingError, next_crossing
from astroengine.engine.eclipses import (
    EclipseError,
    EclipseType,
    LocalLunarEclipse,
    LocalSolarEclipse,
    LunarEclipse,
    Saros,
    SolarEclipse,
    next_local_lunar_eclipse,
    next_local_solar_eclipse,
    next_lunar_eclipse,
    next_solar_eclipse,
)
from astroengine.engine.houses import (
    FALLBACK_SYSTEM,
    HouseCalculationError,
    Houses,
    HouseSystem,
    armc_of_mc,
    calc_houses,
    calc_houses_armc,
)
from astroengine.engine.julian import InvalidDateError, julian_day_ut, utc_from_jd_ut
from astroengine.engine.options import Ayanamsa, CalcOptions, GeoPoint, Zodiac
from astroengine.engine.riseset import (
    HorizonEvent,
    RiseSetError,
    Twilight,
    apparent_altitude,
    next_horizon_event,
)
from astroengine.engine.stars import (
    FixedStar,
    StarPosition,
    StarsUnavailableError,
    calc_fixed_stars,
)

__all__ = [
    "FALLBACK_SYSTEM",
    "Ayanamsa",
    "Body",
    "BodyPosition",
    "BodyUnavailableError",
    "CalcOptions",
    "CrossingError",
    "EclipseError",
    "EclipseType",
    "EngineError",
    "EngineInfo",
    "EngineWarning",
    "EphemerisMode",
    "FixedStar",
    "GeoPoint",
    "HorizonEvent",
    "HouseCalculationError",
    "HouseSystem",
    "Houses",
    "InvalidDateError",
    "LocalLunarEclipse",
    "LocalSolarEclipse",
    "LunarEclipse",
    "Positions",
    "RiseSetError",
    "Saros",
    "SolarEclipse",
    "StarPosition",
    "StarsUnavailableError",
    "Twilight",
    "Zodiac",
    "apparent_altitude",
    "armc_of_mc",
    "calc_declination",
    "calc_fixed_stars",
    "calc_houses",
    "calc_houses_armc",
    "calc_longitude",
    "calc_positions",
    "configure",
    "engine_lock",
    "info",
    "julian_day_ut",
    "moon_illumination",
    "next_crossing",
    "next_horizon_event",
    "next_local_lunar_eclipse",
    "next_local_solar_eclipse",
    "next_lunar_eclipse",
    "next_solar_eclipse",
    "utc_from_jd_ut",
]
