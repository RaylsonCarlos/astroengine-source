"""Electional search: windows of a date range where every chosen condition holds (ADR-0083)."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain import horary as hz
from astroengine.domain.chart import ChartPoint, ChartSettings, ChartWarning, calc_options
from astroengine.domain.dignities import DignityScheme, planet_dignities
from astroengine.domain.errors import RangeTooLargeError
from astroengine.domain.factors import Rulership, sect_of
from astroengine.domain.planetary_hours import PlanetaryHour
from astroengine.domain.void_of_course import VoidPeriod
from astroengine.domain.zodiac import Sign, house_of, signed_delta, zodiac_position
from astroengine.engine import GeoPoint

P = ChartPoint
MAX_DAYS = 31.0
MINUTE = 1.0 / 1440.0
ANGLES = frozenset({1, 4, 7, 10})


class Criterion(StrEnum):
    MOON_NOT_VOID = "moon_not_void"
    MOON_FREE_OF_SUN = "moon_free_of_sun"
    MOON_WAXING = "moon_waxing"
    MOON_NOT_VIA_COMBUSTA = "moon_not_via_combusta"
    MOON_FREE_OF_MALEFICS = "moon_free_of_malefics"
    BENEFIC_ANGULAR = "benefic_angular"
    MALEFICS_NOT_ANGULAR = "malefics_not_angular"
    ASC_RULER_DIGNIFIED = "asc_ruler_dignified"
    ASC_RULER_NOT_COMBUST = "asc_ruler_not_combust"
    MERCURY_DIRECT = "mercury_direct"


DEFAULT_CRITERIA = (
    Criterion.MOON_NOT_VOID,
    Criterion.MOON_FREE_OF_SUN,
    Criterion.MOON_NOT_VIA_COMBUSTA,
)
_HARD = (0.0, 90.0, 180.0, 270.0)  # conjunction, squares, opposition: Moon minus planet


@dataclass(frozen=True, slots=True)
class Window:
    start_jd: float
    end_jd: float
    clipped_start: bool  # holds already at the range start
    clipped_end: bool  # still holds at the range end


@dataclass(frozen=True, slots=True)
class Election:
    criteria: tuple[Criterion, ...]
    ascendant_signs: tuple[Sign, ...]
    hour_rulers: tuple[ChartPoint, ...]


def check_range(start_jd: float, end_jd: float) -> None:
    if end_jd <= start_jd:
        raise ValueError("end must be after start")
    if end_jd - start_jd > MAX_DAYS:
        raise RangeTooLargeError(
            f"the period is {end_jd - start_jd:.1f} days; at most {MAX_DAYS:.0f} days are allowed"
        )


class _Moment:
    """What the criteria read at one instant, computed on demand."""

    def __init__(self, jd: float, ctx: _Context) -> None:
        self.jd = jd
        self.ctx = ctx
        self._lon: dict[P, tuple[float, float]] = {}
        self._houses: engine.Houses | None = None

    def body(self, planet: P) -> tuple[float, float]:
        if planet not in self._lon:
            lon, speed, mode = engine.calc_longitude(
                self.jd, engine.Body(planet.value), self.ctx.options
            )
            if mode is engine.EphemerisMode.MOSHIER:
                self.ctx.moshier = True
            self._lon[planet] = (lon, speed)
        return self._lon[planet]

    def houses(self) -> engine.Houses:
        if self._houses is None:
            s = self.ctx.settings
            self._houses = engine.calc_houses(
                self.jd, self.ctx.place, s.house_system, self.ctx.options
            )
        return self._houses

    def house(self, planet: P) -> int:
        return house_of(self.body(planet)[0], self.houses().cusps)

    def asc_ruler(self) -> P:
        sign = zodiac_position(self.houses().ascendant).sign
        return hz.ruler(sign, Rulership.TRADITIONAL)


@dataclass
class _Context:
    place: GeoPoint
    settings: ChartSettings
    options: engine.CalcOptions
    scheme: DignityScheme
    voids: Sequence[VoidPeriod]
    hours: Sequence[PlanetaryHour]
    moshier: bool = False


def _elongation(m: _Moment) -> float:
    return (m.body(P.MOON)[0] - m.body(P.SUN)[0]) % 360.0


def _free_of_malefics(m: _Moment) -> bool:
    moon = m.body(P.MOON)[0]
    for malefic in (P.MARS, P.SATURN):
        orb = (hz.ORBS[P.MOON] + hz.ORBS[malefic]) / 2.0
        sep = (moon - m.body(malefic)[0]) % 360.0
        if any(abs(signed_delta(sep, t)) <= orb for t in _HARD):
            return False
    return True


def _asc_ruler_dignified(m: _Moment) -> bool:
    r = m.asc_ruler()
    sect = sect_of(m.body(P.SUN)[0], m.houses().ascendant)
    return planet_dignities(r, m.body(r)[0], sect, m.ctx.scheme).score > 0


def _asc_ruler_not_combust(m: _Moment) -> bool:
    r = m.asc_ruler()
    return hz.solar_condition(r, m.body(r)[0], m.body(P.SUN)[0]) is not hz.SolarCondition.COMBUST


def _moon_not_void(m: _Moment) -> bool:
    return not any(v.start_jd <= m.jd < v.end_jd for v in m.ctx.voids)


_TESTS: dict[Criterion, Callable[[_Moment], bool]] = {
    Criterion.MOON_NOT_VOID: _moon_not_void,
    Criterion.MOON_FREE_OF_SUN: lambda m: abs(signed_delta(_elongation(m), 0.0)) >= hz.UNDER_BEAMS,
    Criterion.MOON_WAXING: lambda m: _elongation(m) < 180.0,
    Criterion.MOON_NOT_VIA_COMBUSTA: lambda m: not hz.in_via_combusta(m.body(P.MOON)[0]),
    Criterion.MOON_FREE_OF_MALEFICS: _free_of_malefics,
    Criterion.BENEFIC_ANGULAR: lambda m: any(m.house(p) in ANGLES for p in (P.JUPITER, P.VENUS)),
    Criterion.MALEFICS_NOT_ANGULAR: lambda m: all(
        m.house(p) not in ANGLES for p in (P.MARS, P.SATURN)
    ),
    Criterion.ASC_RULER_DIGNIFIED: _asc_ruler_dignified,
    Criterion.ASC_RULER_NOT_COMBUST: _asc_ruler_not_combust,
    Criterion.MERCURY_DIRECT: lambda m: m.body(P.MERCURY)[1] >= 0.0,
}


def _holds(jd: float, election: Election, ctx: _Context) -> bool:
    m = _Moment(jd, ctx)
    if election.hour_rulers:
        hour = next((h for h in ctx.hours if h.start_jd <= jd < h.end_jd), None)
        if hour is None or hour.ruler not in election.hour_rulers:
            return False
    signs = election.ascendant_signs
    if signs and zodiac_position(m.houses().ascendant).sign not in signs:
        return False
    return all(_TESTS[c](m) for c in election.criteria)


def _edge(ta: float, tb: float, state_a: bool, test: Callable[[float], bool]) -> float:
    """The first minute after ``ta`` whose state differs from ``state_a``."""
    while tb - ta > MINUTE:
        mid = (ta + tb) / 2.0
        if test(mid) == state_a:
            ta = mid
        else:
            tb = mid
    return tb


def search(
    start_jd: float,
    end_jd: float,
    step_minutes: int,
    place: GeoPoint,
    settings: ChartSettings,
    scheme: DignityScheme,
    election: Election,
    voids: Sequence[VoidPeriod] = (),
    hours: Sequence[PlanetaryHour] = (),
) -> tuple[tuple[Window, ...], tuple[ChartWarning, ...]]:
    """Every window of [start_jd, end_jd] where all of ``election`` holds (ADR-0083).

    ``voids`` must cover the range when ``moon_not_void`` is asked, ``hours`` when
    ``hour_rulers`` is given. Edges to the minute.
    """
    check_range(start_jd, end_jd)
    ctx = _Context(place, settings, calc_options(settings, place), scheme, voids, hours)

    def test(t: float) -> bool:
        return _holds(t, election, ctx)

    step = step_minutes * MINUTE
    n = math.ceil((end_jd - start_jd) / step)
    times = [min(start_jd + i * step, end_jd) for i in range(n + 1)]
    windows: list[Window] = []
    opened: float | None = None
    clipped = False
    prev_t, prev = times[0], test(times[0])
    if prev:
        opened, clipped = start_jd, True
    for t in times[1:]:
        now = test(t)
        if now != prev:
            edge = _edge(prev_t, t, prev, test)
            if now:
                opened, clipped = edge, False
            elif opened is not None:
                windows.append(Window(opened, edge, clipped, False))
                opened = None
        prev_t, prev = t, now
    if opened is not None:
        windows.append(Window(opened, end_jd, clipped, True))
    warnings = (
        (
            ChartWarning(
                "moshier_fallback",
                "Swiss Ephemeris data files unavailable for part of the period; used the "
                "lower-precision Moshier ephemeris.",
            ),
        )
        if ctx.moshier
        else ()
    )
    return tuple(windows), warnings
