"""Annual and monthly profections (ADR-0058, ADR-0076).

The year of life N starts at the Nth solar return (default) or birthday; the profected sign is
the Ascendant's sign plus N signs and its ruler is the lord of the year. How a birthday falls on
the calendar depends on the birth time zone, so the caller passes it in (``geo`` stays out).
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from functools import cache

from astroengine import engine
from astroengine.domain.chart import RULERS, BodyResult, Chart, ChartPoint, calc_options
from astroengine.domain.factors import Rulership
from astroengine.domain.returns import ReturnBody, find_return
from astroengine.domain.zodiac import Sign, normalize
from astroengine.engine import GeoPoint, InvalidDateError

TROPICAL_YEAR = 365.24219


class MonthStart(StrEnum):
    EQUAL = "equal"  # default (ADR-0076): twelve equal parts of the year of life
    SOLAR = "solar"  # the Sun reaching the natal Sun plus 30 degrees, 60 degrees, ...


class YearStart(StrEnum):
    SOLAR_RETURN = "solar_return"  # default (ADR-0058)
    BIRTHDAY = "birthday"


@dataclass(frozen=True, slots=True)
class Profection:
    age: int  # completed years of life
    start_jd: float  # this year of life
    end_jd: float  # the next one starts
    sign: Sign
    house: int  # whole signs from the Ascendant, 1-12
    lord: ChartPoint
    lord_body: BodyResult  # the lord in the natal chart
    natal_points: tuple[ChartPoint, ...]  # natal bodies and angles in the profected sign


_SIGNS = tuple(Sign)


def solar_return_starts(natal: Chart, place: GeoPoint) -> Callable[[int], float]:
    """Start of year of life ``n``: the birth for 0, the nth solar return after it otherwise."""

    @cache
    def start(n: int) -> float:
        if n == 0:
            return natal.jd_ut
        return find_return(
            natal, ReturnBody.SUN, natal.jd_ut + (n - 0.5) * TROPICAL_YEAR, place
        ).jd_ut

    return start


def calc_profection(
    natal: Chart, at_jd: float, start_of: Callable[[int], float], rulership: Rulership
) -> Profection:
    """The profection in force at ``at_jd``; ``start_of(n)`` gives when year ``n`` begins.

    Raises ``engine.InvalidDateError`` when ``at_jd`` is before the birth.
    """
    if at_jd < natal.jd_ut:
        raise InvalidDateError("the profection date is before the birth")
    age = max(0, math.floor((at_jd - natal.jd_ut) / TROPICAL_YEAR))
    while age > 0 and start_of(age) > at_jd:
        age -= 1
    while start_of(age + 1) <= at_jd:
        age += 1
    asc = next(a for a in natal.angles if a.point is ChartPoint.ASCENDANT).position.sign
    sign = _SIGNS[(_SIGNS.index(asc) + age) % 12]
    lord = RULERS[rulership][sign]
    points = tuple(b.point for b in natal.bodies if b.position.sign is sign) + tuple(
        a.point for a in natal.angles if a.position.sign is sign
    )
    return Profection(
        age=age,
        start_jd=start_of(age),
        end_jd=start_of(age + 1),
        sign=sign,
        house=age % 12 + 1,
        lord=lord,
        lord_body=next(b for b in natal.bodies if b.point is lord),
        natal_points=points,
    )


@dataclass(frozen=True, slots=True)
class ProfectedMonth:
    number: int  # 1-12
    start_jd: float
    end_jd: float
    sign: Sign
    house: int
    lord: ChartPoint
    lord_body: BodyResult


def calc_month(
    natal: Chart,
    year: Profection,
    at_jd: float,
    month_start: MonthStart,
    rulership: Rulership,
    place: GeoPoint,
) -> ProfectedMonth:
    """The month of ``year`` in force at ``at_jd`` (ADR-0076)."""
    if month_start is MonthStart.EQUAL:
        length = (year.end_jd - year.start_jd) / 12.0
        bounds = [year.start_jd + i * length for i in range(12)] + [year.end_jd]
        k = next((i for i in range(11) if at_jd < bounds[i + 1]), 11)
        start, end = bounds[k], bounds[k + 1]
    else:
        options = calc_options(natal.settings, place)
        sun = next(b for b in natal.bodies if b.point is ChartPoint.SUN).position.longitude
        k, start = 0, year.start_jd
        while True:
            if k == 11:
                end = year.end_jd
                break
            target = normalize(sun + 30.0 * (k + 1))
            end = min(
                engine.next_crossing(engine.Body.SUN, target, start + 1.0, options), year.end_jd
            )
            if at_jd < end:
                break
            k, start = k + 1, end
    sign = _SIGNS[(_SIGNS.index(year.sign) + k) % 12]
    lord = RULERS[rulership][sign]
    return ProfectedMonth(
        number=k + 1,
        start_jd=start,
        end_jd=end,
        sign=sign,
        house=(year.house - 1 + k) % 12 + 1,
        lord=lord,
        lord_body=next(b for b in natal.bodies if b.point is lord),
    )
