"""Next moment the Sun or the Moon reaches a longitude (returns, ADR-0037)."""

from __future__ import annotations

import swisseph as swe

from astroengine.engine.bodies import Body
from astroengine.engine.core import EngineError, engine_lock
from astroengine.engine.options import CalcOptions, apply

_CROSSERS = {Body.SUN: swe.solcross_ut, Body.MOON: swe.mooncross_ut}


class CrossingError(EngineError):
    """The crossing search failed."""


def next_crossing(
    body: Body, longitude: float, jd_start: float, options: CalcOptions | None = None
) -> float:
    """First Julian Day (UT) at or after ``jd_start`` when ``body`` is at ``longitude``.

    Longitude in the zodiac and for the observer of ``options`` (sidereal and topocentric flags
    are honoured by Swiss Ephemeris). Only the Sun and the Moon are supported.
    """
    try:
        cross = _CROSSERS[body]
    except KeyError:
        raise ValueError(f"no crossing search for {body.value}") from None
    options = options or CalcOptions()
    with engine_lock():
        flags = swe.FLG_SWIEPH | apply(options)
        try:
            return float(cross(longitude % 360.0, jd_start, flags))
        except swe.Error as exc:
            raise CrossingError(str(exc)) from exc
