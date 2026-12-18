"""Time lords: firdaria and zodiacal releasing (ADR-0065).

Both divide a life into periods. Firdaria count years of life (whose starts the caller gives,
as for profections); zodiacal releasing counts fixed-length years of ``year_days`` days from the
birth. Pure arithmetic over the natal chart.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from astroengine.domain.chart import RULERS, Chart, ChartPoint
from astroengine.domain.errors import RangeTooLargeError
from astroengine.domain.factors import FortuneFormula, LotName, Rulership, SectName
from astroengine.domain.zodiac import Sign, normalize, zodiac_position
from astroengine.engine import InvalidDateError

MAX_PERIODS = 10_000  # as MAX_EVENTS of the searches (ADR-0035)
_SIGNS = tuple(Sign)
_SUN, _MOON, _MERCURY, _VENUS, _MARS, _JUPITER, _SATURN = (
    ChartPoint.SUN,
    ChartPoint.MOON,
    ChartPoint.MERCURY,
    ChartPoint.VENUS,
    ChartPoint.MARS,
    ChartPoint.JUPITER,
    ChartPoint.SATURN,
)
_NORTH, _SOUTH = ChartPoint.NORTH_NODE, ChartPoint.SOUTH_NODE


# --- firdaria ------------------------------------------------------------------------------


class NocturnalNodes(StrEnum):
    """Where the nodal periods fall in a night chart (ADR-0065)."""

    END = "end"  # default: after Mercury, as in a day chart
    AFTER_MARS = "after_mars"  # a variant in Bonatti


FIRDARIA_YEARS: dict[ChartPoint, int] = {
    _SUN: 10,
    _VENUS: 8,
    _MERCURY: 13,
    _MOON: 9,
    _SATURN: 11,
    _JUPITER: 12,
    _MARS: 7,
    _NORTH: 3,
    _SOUTH: 2,
}
FIRDARIA_CYCLE = 75
_DAY = (_SUN, _VENUS, _MERCURY, _MOON, _SATURN, _JUPITER, _MARS, _NORTH, _SOUTH)
_NIGHT = (_MOON, _SATURN, _JUPITER, _MARS, _SUN, _VENUS, _MERCURY, _NORTH, _SOUTH)
_NIGHT_AFTER_MARS = (_MOON, _SATURN, _JUPITER, _MARS, _NORTH, _SOUTH, _SUN, _VENUS, _MERCURY)
CHALDEAN = (_SATURN, _JUPITER, _MARS, _SUN, _VENUS, _MERCURY, _MOON)


def firdaria_sequence(sect: SectName, nodes: NocturnalNodes) -> tuple[ChartPoint, ...]:
    if sect is SectName.DAY:
        return _DAY
    return _NIGHT if nodes is NocturnalNodes.END else _NIGHT_AFTER_MARS


@dataclass(frozen=True, slots=True)
class SubPeriod:
    lord: ChartPoint
    start_jd: float
    end_jd: float


@dataclass(frozen=True, slots=True)
class FirdariaPeriod:
    lord: ChartPoint
    start_jd: float
    end_jd: float
    years: int
    sub_periods: tuple[SubPeriod, ...]  # seven for a planet, none for a node


@dataclass(frozen=True, slots=True)
class Firdaria:
    sect: SectName
    periods: tuple[FirdariaPeriod, ...]
    current: tuple[ChartPoint, ChartPoint | None] | None  # (lord, sub-lord) at ``at``


def year_to_jd(years: float, start_of: Callable[[int], float]) -> float:
    """The instant ``years`` of life after the birth: year ``k`` runs from ``start_of(k)`` to
    ``start_of(k + 1)``, and a fraction of it is placed linearly between them (ADR-0065)."""
    whole = math.floor(years)
    fraction = years - whole
    start = start_of(whole)
    if fraction == 0.0:
        return start
    return start + fraction * (start_of(whole + 1) - start)


def calc_firdaria(
    natal: Chart,
    start_of: Callable[[int], float],
    nodes: NocturnalNodes,
    at_jd: float | None = None,
) -> Firdaria:
    """The firdaria of the first 75 years and, when ``at_jd`` is later, the restarted cycles up
    to the period containing it (ADR-0065).

    Raises ``engine.InvalidDateError`` when ``at_jd`` is before the birth.
    """
    if at_jd is not None and at_jd < natal.jd_ut:
        raise InvalidDateError("the firdaria date is before the birth")
    sect = natal.factors.sect.chart
    sequence = firdaria_sequence(sect, nodes)
    periods: list[FirdariaPeriod] = []
    current: tuple[ChartPoint, ChartPoint | None] | None = None
    cycle = 0
    while True:
        offset = cycle * FIRDARIA_CYCLE
        start = 0
        for lord in sequence:
            years = FIRDARIA_YEARS[lord]
            begin, end = offset + start, offset + start + years
            if cycle > 0 and (at_jd is None or year_to_jd(begin, start_of) > at_jd):
                return Firdaria(sect, tuple(periods), current)
            period = _firdaria_period(lord, begin, end, start_of)
            periods.append(period)
            if at_jd is not None and period.start_jd <= at_jd < period.end_jd:
                sub = next((s.lord for s in period.sub_periods if s.end_jd > at_jd), None)
                current = (lord, sub)
            start += years
        cycle += 1


def _firdaria_period(
    lord: ChartPoint, begin: int, end: int, start_of: Callable[[int], float]
) -> FirdariaPeriod:
    years = end - begin
    subs: list[SubPeriod] = []
    if lord in CHALDEAN:
        first = CHALDEAN.index(lord)
        for i in range(7):
            sub_lord = CHALDEAN[(first + i) % 7]
            a = begin + years * i / 7.0
            b = begin + years * (i + 1) / 7.0
            subs.append(SubPeriod(sub_lord, year_to_jd(a, start_of), year_to_jd(b, start_of)))
    return FirdariaPeriod(
        lord, year_to_jd(begin, start_of), year_to_jd(end, start_of), years, tuple(subs)
    )


# --- zodiacal releasing --------------------------------------------------------------------


class ReleasingLot(StrEnum):
    SPIRIT = "spirit"  # default (ADR-0065)
    FORTUNE = "fortune"


# Minor years of each sign's ruler (Valens, Anthology IV).
SIGN_YEARS: dict[Sign, int] = {
    Sign.ARIES: 15,
    Sign.TAURUS: 8,
    Sign.GEMINI: 20,
    Sign.CANCER: 25,
    Sign.LEO: 19,
    Sign.VIRGO: 20,
    Sign.LIBRA: 8,
    Sign.SCORPIO: 15,
    Sign.SAGITTARIUS: 12,
    Sign.CAPRICORN: 27,
    Sign.AQUARIUS: 30,
    Sign.PISCES: 12,
}
MAX_LEVEL = 4
YEAR_DAYS = (360.0, 365.25)  # Valens' 360-day year (default) or a calendar year
_PEAKS = (1, 4, 7, 10)  # signs angular to Fortune's, counted inclusively


@dataclass(frozen=True, slots=True)
class ReleasingPeriod:
    level: int  # 1 to 4
    sign: Sign
    ruler: ChartPoint  # traditional ruler
    start_jd: float
    end_jd: float
    loosing_of_bond: bool  # this period jumped to the sign opposite its parent's
    angle_from_fortune: int | None  # 1, 4, 7 or 10 when angular to Fortune's sign


def spirit(
    ascendant: float, sun: float, moon: float, sect: SectName, formula: FortuneFormula
) -> float:
    """Lot of Spirit: the reverse of Fortune (ADR-0065)."""
    if sect is SectName.NIGHT and formula is FortuneFormula.REVERSED:
        return normalize(ascendant + moon - sun)
    return normalize(ascendant + sun - moon)


def lot_longitude(natal: Chart, lot: ReleasingLot) -> float:
    fortune = next(x for x in natal.factors.lots if x.name is LotName.FORTUNE)
    if lot is ReleasingLot.FORTUNE:
        return fortune.position.longitude
    lons = {b.point: b.position.longitude for b in natal.bodies}
    asc = next(a for a in natal.angles if a.point is ChartPoint.ASCENDANT)
    return spirit(
        asc.position.longitude,
        lons[_SUN],
        lons[_MOON],
        natal.factors.sect.chart,
        natal.settings.fortune,
    )


def calc_releasing(
    natal: Chart,
    lot: ReleasingLot,
    year_days: float,
    levels: int,
    start_jd: float,
    end_jd: float,
) -> tuple[ReleasingPeriod, ...]:
    """Periods of levels 1 to ``levels`` overlapping [start_jd, end_jd], by start then level.

    Raises ``RangeTooLargeError`` beyond ``MAX_PERIODS`` periods.
    """
    if not 1 <= levels <= MAX_LEVEL:
        raise ValueError("levels out of range")
    if end_jd < start_jd:
        raise ValueError("end before start")
    origin = _SIGNS.index(zodiac_position(lot_longitude(natal, lot)).sign)
    fortune = _SIGNS.index(
        next(x for x in natal.factors.lots if x.name is LotName.FORTUNE).position.sign
    )
    out: list[ReleasingPeriod] = []

    def emit(level: int, sign: int, start: float, end: float, loosed: bool) -> None:
        place = (sign - fortune) % 12 + 1
        out.append(
            ReleasingPeriod(
                level,
                _SIGNS[sign],
                RULERS[Rulership.TRADITIONAL][_SIGNS[sign]],
                start,
                end,
                loosed,
                place if place in _PEAKS else None,
            )
        )
        if len(out) > MAX_PERIODS:
            raise RangeTooLargeError(
                f"more than {MAX_PERIODS} periods; use fewer levels or a shorter period"
            )

    def release(level: int, parent: int, start: float, end: float) -> None:
        """Sub-periods of a parent period in sign ``parent`` (level 1: the lot's sign, from the
        birth with no end)."""
        unit = year_days / 12 ** (level - 1)
        sign, t, run, loosed = parent, start, 0, False
        while t < end and t <= end_jd:
            length = SIGN_YEARS[_SIGNS[sign]] * unit
            stop = min(t + length, end)
            if stop > start_jd:
                emit(level, sign, t, stop, loosed)
                if level < levels:
                    release(level + 1, sign, t, stop)
            t, run, loosed = stop, run + 1, False
            if level > 1 and run == 12:
                # Loosing of the bond: after all twelve signs, jump to the parent's opposite.
                sign, run, loosed = (parent + 6) % 12, 0, True
            else:
                sign = (sign + 1) % 12

    release(1, origin, natal.jd_ut, math.inf)
    out.sort(key=lambda p: (p.start_jd, p.level))
    return tuple(out)
