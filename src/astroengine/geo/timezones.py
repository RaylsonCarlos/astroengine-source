"""IANA time zones: lookup by coordinates and loading pinned to the ``tzdata`` package.

Zones are always read from the ``tzdata`` package, never from the operating system's tzdb, so
WSL, CI and the Docker image resolve local times identically and ``/health`` can report the
tzdb version actually used (ADR-0016).
"""

from __future__ import annotations

import re
import threading
from functools import lru_cache
from importlib import resources
from zoneinfo import ZoneInfo

import tzdata
from timezonefinder import TimezoneFinder

TZDB_VERSION: str = tzdata.IANA_VERSION

_ZONE_KEY = re.compile(r"[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+)*")
_finder: TimezoneFinder | None = None
_finder_lock = threading.Lock()


class UnknownTimezoneError(ValueError):
    def __init__(self, key: str) -> None:
        super().__init__(f"unknown IANA time zone {key!r}")
        self.key = key


@lru_cache(maxsize=512)
def zone(key: str) -> ZoneInfo:
    """The IANA zone ``key`` from the pinned ``tzdata`` package."""
    if not _ZONE_KEY.fullmatch(key):
        raise UnknownTimezoneError(key)
    path = resources.files("tzdata").joinpath("zoneinfo", *key.split("/"))
    if not path.is_file():
        raise UnknownTimezoneError(key)
    with path.open("rb") as f:
        return ZoneInfo.from_file(f, key=key)


def timezone_at(lat: float, lon: float) -> str:
    """IANA zone id at a point, from offline boundary data. Oceans give ``Etc/GMT±N``."""
    global _finder
    with _finder_lock:  # TimezoneFinder instances are not documented as thread-safe
        if _finder is None:
            _finder = TimezoneFinder()
        key = _finder.timezone_at(lat=lat, lng=lon)
    if key is None:  # not expected: the boundary data covers the oceans too
        raise UnknownTimezoneError(f"<none at {lat}, {lon}>")
    return key
