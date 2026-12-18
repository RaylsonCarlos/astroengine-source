"""Engine lifecycle and the global lock around Swiss Ephemeris state.

The C library keeps process-global state (ephemeris path, sidereal mode, topocentric
position, open file handles). Two requests configuring it differently at the same time would
corrupt each other's results, so every call sequence that sets state and then computes must
run inside ``engine_lock()`` (ADR-0003).

pyswisseph builds the C library with thread-local storage: every thread has its own copy of that
state, starting from the defaults. A path set at startup is therefore invisible to the server's
worker threads, which would silently compute with Moshier. ``engine_lock()`` applies the configured
path in each thread the first time the thread enters the engine (ADR-0020).
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import swisseph as swe

# Files needed for full precision over 1800-2399 CE. seas_18 is required for Chiron:
# the built-in Moshier fallback does not compute asteroids.
REQUIRED_FILES: tuple[str, ...] = ("sepl_18.se1", "semo_18.se1", "seas_18.se1")
STARS = "sefstars.txt"  # optional: listed when present, never required (ADR-0060)

_lock = threading.RLock()
_ephe_path: Path | None = None
_thread = threading.local()  # .ephe_path: the path this thread's library state was given


class EphemerisMode(StrEnum):
    SWISS = "swiss"  # data files present: full precision, asteroids available
    MOSHIER = "moshier"  # analytical fallback: lower precision, no asteroids (no Chiron)


@dataclass(frozen=True, slots=True)
class EngineInfo:
    swisseph_version: str
    ephemeris_path: str | None
    ephemeris_files: tuple[str, ...]
    missing_files: tuple[str, ...]
    mode: EphemerisMode


@dataclass(frozen=True, slots=True)
class EngineWarning:
    """A non-fatal oddity in a result (fallback taken, lower precision...). Never swallowed."""

    code: str
    message: str


class EngineError(Exception):
    """Base class for calculation failures raised by the engine."""


def ephemeris_used(flags: int) -> EphemerisMode:
    """Ephemeris that actually produced a result, from the flags Swiss Ephemeris returns.

    The library silently falls back to Moshier when data files are missing, so the returned flags
    are the only reliable signal.
    """
    return EphemerisMode.SWISS if flags & swe.FLG_SWIEPH else EphemerisMode.MOSHIER


@contextmanager
def engine_lock() -> Iterator[None]:
    """Serialize access to the Swiss Ephemeris state, set up for the calling thread."""
    with _lock:
        if _ephe_path is not None and getattr(_thread, "ephe_path", None) != _ephe_path:
            swe.set_ephe_path(str(_ephe_path))
            _thread.ephe_path = _ephe_path
        yield


def configure(ephe_path: Path) -> None:
    """Point the engine at the directory holding the *.se1 files, for every thread.

    Call once at startup; threads pick the path up on their next ``engine_lock()``.
    """
    global _ephe_path
    with _lock:
        _ephe_path = ephe_path
        swe.set_ephe_path(str(ephe_path))
        _thread.ephe_path = ephe_path


def info() -> EngineInfo:
    path = _ephe_path
    present = (
        tuple(sorted(p.name for p in path.iterdir() if p.suffix == ".se1" or p.name == STARS))
        if path and path.is_dir()
        else ()
    )
    missing = tuple(f for f in REQUIRED_FILES if f not in present)
    return EngineInfo(
        swisseph_version=str(swe.version),
        ephemeris_path=str(path) if path else None,
        ephemeris_files=present,
        missing_files=missing,
        mode=EphemerisMode.MOSHIER if missing else EphemerisMode.SWISS,
    )
