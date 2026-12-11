"""Offline geocoding (GeoNames -> SQLite FTS5), time zones and local-time resolution.

ADR-0004 (data and store), ADR-0007 (ambiguity), ADR-0008 (local time), ADR-0014..0016.
"""

from astroengine.geo.localtime import (
    ResolvedTime,
    TimeSource,
    TimeWarning,
    resolve_local_time,
)
from astroengine.geo.places import (
    MAX_LIMIT,
    AmbiguousLocationError,
    GeoDbInfo,
    GeoError,
    GeoUnavailableError,
    LocationNotFoundError,
    MatchKind,
    Place,
    PlaceDb,
    SearchHit,
)
from astroengine.geo.timezones import TZDB_VERSION, UnknownTimezoneError, timezone_at, zone

__all__ = [
    "MAX_LIMIT",
    "TZDB_VERSION",
    "AmbiguousLocationError",
    "GeoDbInfo",
    "GeoError",
    "GeoUnavailableError",
    "LocationNotFoundError",
    "MatchKind",
    "Place",
    "PlaceDb",
    "ResolvedTime",
    "SearchHit",
    "TimeSource",
    "TimeWarning",
    "UnknownTimezoneError",
    "resolve_local_time",
    "timezone_at",
    "zone",
]
