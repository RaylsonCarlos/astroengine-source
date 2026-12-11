"""Swiss Ephemeris adapter.

This package is the ONLY place allowed to import ``swisseph`` (ADR-0003). Everything else talks
to the engine through the names exported here.
"""

from astroengine.engine.bodies import (
    Body,
    BodyPosition,
    BodyUnavailableError,
    Positions,
    calc_positions,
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
from astroengine.engine.houses import (
    FALLBACK_SYSTEM,
    HouseCalculationError,
    Houses,
    HouseSystem,
    calc_houses,
)
from astroengine.engine.julian import InvalidDateError, julian_day_ut
from astroengine.engine.options import Ayanamsa, CalcOptions, GeoPoint, Zodiac

__all__ = [
    "FALLBACK_SYSTEM",
    "Ayanamsa",
    "Body",
    "BodyPosition",
    "BodyUnavailableError",
    "CalcOptions",
    "EngineError",
    "EngineInfo",
    "EngineWarning",
    "EphemerisMode",
    "GeoPoint",
    "HouseCalculationError",
    "HouseSystem",
    "Houses",
    "InvalidDateError",
    "Positions",
    "Zodiac",
    "calc_houses",
    "calc_positions",
    "configure",
    "engine_lock",
    "info",
    "julian_day_ut",
]
