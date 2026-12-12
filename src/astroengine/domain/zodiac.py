"""Zodiac signs and house placement of ecliptic longitudes."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

SIGN_WIDTH = 30.0


class Sign(StrEnum):
    ARIES = "aries"
    TAURUS = "taurus"
    GEMINI = "gemini"
    CANCER = "cancer"
    LEO = "leo"
    VIRGO = "virgo"
    LIBRA = "libra"
    SCORPIO = "scorpio"
    SAGITTARIUS = "sagittarius"
    CAPRICORN = "capricorn"
    AQUARIUS = "aquarius"
    PISCES = "pisces"


_SIGNS = tuple(Sign)


@dataclass(frozen=True, slots=True)
class ZodiacPosition:
    longitude: float  # [0, 360)
    sign: Sign
    degree_in_sign: float  # [0, 30)


def normalize(longitude: float) -> float:
    """``longitude`` in [0, 360). Guards the float edge case where ``x % 360.0 == 360.0``."""
    lon = longitude % 360.0
    return 0.0 if lon >= 360.0 else lon


def zodiac_position(longitude: float) -> ZodiacPosition:
    lon = normalize(longitude)
    index = min(int(lon // SIGN_WIDTH), 11)
    return ZodiacPosition(lon, _SIGNS[index], lon - index * SIGN_WIDTH)


def house_of(longitude: float, cusps: Sequence[float]) -> int:
    """House number (1-12) holding ``longitude``, by ecliptic longitude only.

    House ``n`` spans from cusp ``n`` (inclusive) to cusp ``n+1`` (exclusive), counterclockwise,
    wrapping through 0 deg Aries. Zero-width houses can never hold a point.
    """
    if len(cusps) != 12:
        raise ValueError(f"expected 12 cusps, got {len(cusps)}")
    lon = normalize(longitude)
    for i in range(12):
        start, end = cusps[i], cusps[(i + 1) % 12]
        if (lon - start) % 360.0 < (end - start) % 360.0:
            return i + 1
    raise ValueError(f"cusps do not cover longitude {lon}: {tuple(cusps)}")


def signed_delta(lon_a: float, lon_b: float) -> float:
    """``lon_a - lon_b`` wrapped to (-180, 180]."""
    d = (lon_a - lon_b) % 360.0
    return d - 360.0 if d > 180.0 else d


def midpoint(lon_a: float, lon_b: float) -> float:
    """Short-arc midpoint (ADR-0038): ``a + Δ/2`` with ``Δ = b - a`` wrapped to (-180, 180]."""
    return normalize(lon_a + signed_delta(lon_b, lon_a) / 2.0)
