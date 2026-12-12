"""Rise, set, meridian transits and twilight (ADR-0041)."""

from __future__ import annotations

from enum import StrEnum

import swisseph as swe

from astroengine.engine.bodies import Body
from astroengine.engine.core import EngineError, engine_lock
from astroengine.engine.options import GeoPoint

# International Standard Atmosphere for refraction (ADR-0041, ADR-0042).
PRESSURE_HPA = 1013.25
TEMPERATURE_C = 15.0


class RiseSetError(EngineError):
    """A rise/set search failed."""


class HorizonEvent(StrEnum):
    RISE = "rise"
    SET = "set"
    UPPER_TRANSIT = "upper_transit"
    LOWER_TRANSIT = "lower_transit"


class Twilight(StrEnum):
    CIVIL = "civil"  # Sun centre at -6 deg
    NAUTICAL = "nautical"  # -12 deg
    ASTRONOMICAL = "astronomical"  # -18 deg


_EVENTS = {
    HorizonEvent.RISE: swe.CALC_RISE,
    HorizonEvent.SET: swe.CALC_SET,
    HorizonEvent.UPPER_TRANSIT: swe.CALC_MTRANSIT,
    HorizonEvent.LOWER_TRANSIT: swe.CALC_ITRANSIT,
}
_TWILIGHT = {
    Twilight.CIVIL: swe.BIT_CIVIL_TWILIGHT,
    Twilight.NAUTICAL: swe.BIT_NAUTIC_TWILIGHT,
    Twilight.ASTRONOMICAL: swe.BIT_ASTRO_TWILIGHT,
}


def next_horizon_event(
    jd_start: float,
    body: Body,
    event: HorizonEvent,
    place: GeoPoint,
    *,
    disc_center: bool = False,
    refraction: bool = True,
    twilight: Twilight | None = None,
) -> float | None:
    """First Julian Day (UT) after ``jd_start`` of ``event``, or ``None`` if circumpolar.

    Rise and set use the upper limb with standard refraction by default (the almanac definition);
    ``twilight`` (Sun only, rise = dawn, set = dusk) uses the Sun's centre at the twilight depth.
    """
    rsmi = _EVENTS[event]
    if event in (HorizonEvent.RISE, HorizonEvent.SET):
        if twilight is not None:
            if body is not Body.SUN:
                raise ValueError("twilight applies to the Sun only")
            rsmi |= _TWILIGHT[twilight]
        else:
            if disc_center:
                rsmi |= swe.BIT_DISC_CENTER
            if not refraction:
                rsmi |= swe.BIT_NO_REFRACTION
    geopos = (place.longitude, place.latitude, place.altitude_m)
    with engine_lock():
        try:
            res, tret = swe.rise_trans(
                jd_start, body.se_id, rsmi, geopos, PRESSURE_HPA, TEMPERATURE_C, swe.FLG_SWIEPH
            )
        except swe.Error as exc:
            raise RiseSetError(str(exc)) from exc
    return None if res == -2 else float(tret[0])


def apparent_altitude(jd_ut: float, body: Body, place: GeoPoint) -> float:
    """Apparent (refracted) altitude of the body's centre above the horizon, in degrees."""
    geopos = (place.longitude, place.latitude, place.altitude_m)
    with engine_lock():
        try:
            values, _ = swe.calc_ut(jd_ut, body.se_id, swe.FLG_SWIEPH)
            _, _, apparent = swe.azalt(
                jd_ut, swe.ECL2HOR, geopos, PRESSURE_HPA, TEMPERATURE_C, values[:3]
            )
        except swe.Error as exc:
            raise RiseSetError(str(exc)) from exc
    return float(apparent)
