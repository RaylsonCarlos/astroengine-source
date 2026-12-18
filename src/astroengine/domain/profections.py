"""Annual profections (ADR-0058).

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

from astroengine.domain.chart import RULERS, BodyResult, Chart, ChartPoint
from astroengine.domain.factors import Rulership
from astroengine.domain.returns import ReturnBody, find_return
from astroengine.domain.zodiac import Sign
from astroengine.engine import GeoPoint, InvalidDateError

TROPICAL_YEAR = 365.24219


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
        return find_return(natal, ReturnBody.SUN, natal.jd_ut + (n - 0.5) * TROPICAL_YEAR, place)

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
