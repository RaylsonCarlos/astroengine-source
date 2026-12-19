"""Planetary hours (ADR-0077)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain.chart import ChartPoint
from astroengine.domain.dignities import CHALDEAN
from astroengine.engine import Body, GeoPoint, HorizonEvent

P = ChartPoint
# Python's weekday(): Monday is 0.
WEEKDAY_RULERS = (P.MOON, P.MARS, P.MERCURY, P.JUPITER, P.VENUS, P.SATURN, P.SUN)


class HourSystem(StrEnum):
    SEASONAL = "seasonal"  # default: twelve equal parts of the daylight and of the night
    EQUAL = "equal"  # 60-minute hours from sunrise


@dataclass(frozen=True, slots=True)
class PlanetaryHour:
    number: int  # 1-24
    ruler: ChartPoint
    start_jd: float
    end_jd: float
    daytime: bool


@dataclass(frozen=True, slots=True)
class PlanetaryDay:
    day_ruler: ChartPoint
    sunrise: float
    sunset: float
    next_sunrise: float
    hours: tuple[PlanetaryHour, ...]
    polar: bool  # no sunrise or sunset: the fallback times were used


def _sun_times(
    midnight_jd: float,
    next_midnight_jd: float,
    place: GeoPoint,
    disc_center: bool,
    refraction: bool,
) -> tuple[float, float, float] | None:
    def first(after: float, event: HorizonEvent) -> float | None:
        return engine.next_horizon_event(
            after, Body.SUN, event, place, disc_center=disc_center, refraction=refraction
        )

    rise = first(midnight_jd, HorizonEvent.RISE)
    if rise is None or rise >= next_midnight_jd:
        return None
    set_ = first(rise, HorizonEvent.SET)
    if set_ is None or set_ - rise >= 1.0:
        return None
    following = first(set_, HorizonEvent.RISE)
    if following is None or following - set_ >= 1.0:
        return None
    return rise, set_, following


def planetary_hours(
    midnight_jd: float,
    next_midnight_jd: float,
    place: GeoPoint,
    weekday: int,
    system: HourSystem,
    fallback: tuple[float, float, float],
    *,
    disc_center: bool = False,
    refraction: bool = True,
) -> PlanetaryDay:
    """The planetary day of the local date starting at ``midnight_jd``; ``weekday`` is that
    date's (Monday 0). ``fallback``: sunrise, sunset and next sunrise to use when the Sun does
    not rise or set that day."""
    times = _sun_times(midnight_jd, next_midnight_jd, place, disc_center, refraction)
    polar = times is None
    rise, set_, following = fallback if times is None else times
    ruler = WEEKDAY_RULERS[weekday]
    first = CHALDEAN.index(ruler)
    hours: list[PlanetaryHour] = []
    for i in range(24):
        if system is HourSystem.EQUAL:
            start = rise + i / 24.0
            end = following if i == 23 else rise + (i + 1) / 24.0
            daytime = start < set_
        elif i < 12:
            length = (set_ - rise) / 12.0
            start, end, daytime = rise + i * length, rise + (i + 1) * length, True
            end = set_ if i == 11 else end
        else:
            length = (following - set_) / 12.0
            start = set_ + (i - 12) * length
            end = following if i == 23 else set_ + (i - 11) * length
            daytime = False
        hours.append(PlanetaryHour(i + 1, CHALDEAN[(first + i) % 7], start, end, daytime))
    return PlanetaryDay(ruler, rise, set_, following, tuple(hours), polar)
