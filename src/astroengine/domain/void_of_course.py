"""Void-of-course Moon: from its last exact Ptolemaic aspect in a sign to the next ingress
(ADR-0069)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from itertools import pairwise

from astroengine import engine
from astroengine.domain.aspects import AspectType
from astroengine.domain.chart import ChartPoint, ChartWarning
from astroengine.domain.errors import RangeTooLargeError
from astroengine.domain.transits import solve_root
from astroengine.domain.zodiac import Sign, normalize, signed_delta
from astroengine.engine import Body, CalcOptions

MAX_DAYS = 3660.0  # as lunations (ADR-0052); the worst case takes ~0.8 s in-process
_STEP = 1.0  # the Moon gains at most ~16 degrees a day on any planet: one target per step
_MARGIN = 3.0  # days: longer than the Moon's longest stay in a sign (~2.7 days)


class VoidDefinition(StrEnum):
    MODERN = "modern"  # default: Sun to Pluto
    TRADITIONAL = "traditional"  # Sun to Saturn


_PLANETS = (
    Body.SUN,
    Body.MERCURY,
    Body.VENUS,
    Body.MARS,
    Body.JUPITER,
    Body.SATURN,
    Body.URANUS,
    Body.NEPTUNE,
    Body.PLUTO,
)
BODIES: dict[VoidDefinition, tuple[Body, ...]] = {
    VoidDefinition.MODERN: _PLANETS,
    VoidDefinition.TRADITIONAL: _PLANETS[:6],
}
# Moon minus planet, wrapped to [0, 360): the Ptolemaic aspects on both sides.
_TARGETS: tuple[tuple[float, AspectType], ...] = (
    (0.0, AspectType.CONJUNCTION),
    (60.0, AspectType.SEXTILE),
    (90.0, AspectType.SQUARE),
    (120.0, AspectType.TRINE),
    (180.0, AspectType.OPPOSITION),
    (240.0, AspectType.TRINE),
    (270.0, AspectType.SQUARE),
    (300.0, AspectType.SEXTILE),
)
_SIGNS = tuple(Sign)


@dataclass(frozen=True, slots=True)
class VoidPeriod:
    start_jd: float  # the last exact aspect, or the ingress into ``sign`` when there was none
    end_jd: float  # the ingress into ``next_sign``
    sign: Sign
    next_sign: Sign
    last_body: ChartPoint | None
    last_aspect: AspectType | None


@dataclass(frozen=True, slots=True)
class _Bracket:
    body: Body
    target: float
    aspect: AspectType
    ta: float
    tb: float
    fa: float
    fb: float


class _Sky:
    """Engine samples with the Moshier warning of ADR-0052."""

    def __init__(self, options: CalcOptions) -> None:
        self.options = options
        self.warnings: dict[str, ChartWarning] = {}

    def __call__(self, jd_ut: float, body: Body) -> tuple[float, float]:
        lon, speed, mode = engine.calc_longitude(jd_ut, body, self.options)
        if mode is engine.EphemerisMode.MOSHIER:
            self.warnings.setdefault(
                "moshier_fallback",
                ChartWarning(
                    "moshier_fallback",
                    "Swiss Ephemeris data files unavailable for part of the period; used the "
                    "lower-precision Moshier ephemeris.",
                ),
            )
        return lon, speed


def check_range(start_jd: float, end_jd: float) -> None:
    if end_jd - start_jd > MAX_DAYS:
        raise RangeTooLargeError(
            f"the period is {end_jd - start_jd:.0f} days; at most {MAX_DAYS:.0f} days are allowed"
        )


def find_void_periods(
    start_jd: float, end_jd: float, definition: VoidDefinition, options: CalcOptions
) -> tuple[tuple[VoidPeriod, ...], tuple[ChartWarning, ...]]:
    """Every void period overlapping [start_jd, end_jd], whole, in time order (ADR-0069).

    Geocentric: ``options`` gives only the zodiac. Times to about one second.
    """
    check_range(start_jd, end_jd)
    if end_jd < start_jd:
        raise ValueError("end must not be before start")
    options = CalcOptions(zodiac=options.zodiac, ayanamsa=options.ayanamsa)
    sky = _Sky(options)
    bodies = BODIES[definition]
    lo, hi = start_jd - _MARGIN, end_jd + _MARGIN

    ingresses: list[tuple[float, int]] = []  # time, index of the sign entered
    brackets: list[_Bracket] = []
    ta = lo
    moon_a, _ = sky(ta, Body.MOON)
    sep_a = {b: normalize(moon_a - sky(ta, b)[0]) for b in bodies}
    for i in range(1, math.ceil((hi - lo) / _STEP) + 1):
        tb = min(lo + i * _STEP, hi)
        moon_b, _ = sky(tb, Body.MOON)
        boundary = (math.floor(moon_a / 30.0) + 1) * 30.0
        if 0.0 < normalize(boundary - moon_a) <= normalize(moon_b - moon_a):
            ingresses.append(
                (_ingress(sky, boundary, ta, tb, moon_a, moon_b), _sign_index(boundary))
            )
        for b in bodies:
            sep_b = normalize(moon_b - sky(tb, b)[0])
            arc = normalize(sep_b - sep_a[b])
            for target, aspect in _TARGETS:
                if 0.0 < normalize(target - sep_a[b]) <= arc:
                    fa, fb = signed_delta(sep_a[b], target), signed_delta(sep_b, target)
                    brackets.append(_Bracket(b, target, aspect, ta, tb, fa, fb))
            sep_a[b] = sep_b
        ta, moon_a = tb, moon_b

    periods: list[VoidPeriod] = []
    for (enter, sign), (leave, next_sign) in pairwise(ingresses):
        if leave < start_jd or enter > end_jd:
            continue
        last = _last_aspect(
            sky, [b for b in brackets if b.tb > enter and b.ta < leave], enter, leave
        )
        periods.append(
            VoidPeriod(
                start_jd=enter if last is None else last[0],
                end_jd=leave,
                sign=_SIGNS[sign],
                next_sign=_SIGNS[next_sign],
                last_body=None if last is None else ChartPoint(last[1].value),
                last_aspect=None if last is None else last[2],
            )
        )
    return tuple(p for p in periods if p.end_jd >= start_jd and p.start_jd <= end_jd), tuple(
        sky.warnings.values()
    )


def void_at(
    jd_ut: float, definition: VoidDefinition, options: CalcOptions
) -> tuple[VoidPeriod | None, tuple[ChartWarning, ...]]:
    """The void period containing ``jd_ut`` (start included, end excluded), if any."""
    periods, warnings = find_void_periods(jd_ut, jd_ut, definition, options)
    found = next((p for p in periods if p.start_jd <= jd_ut < p.end_jd), None)
    return found, warnings


def _sign_index(boundary: float) -> int:
    return round(normalize(boundary) / 30.0) % 12


def _ingress(sky: _Sky, boundary: float, ta: float, tb: float, la: float, lb: float) -> float:
    def f(t: float) -> tuple[float, float]:
        lon, speed = sky(t, Body.MOON)
        return signed_delta(lon, boundary), speed

    return solve_root(f, ta, tb, signed_delta(la, boundary), signed_delta(lb, boundary))


def _last_aspect(
    sky: _Sky, candidates: list[_Bracket], enter: float, leave: float
) -> tuple[float, Body, AspectType] | None:
    """The latest exact aspect in (enter, leave]; brackets are solved latest first, and the
    search stops once no remaining bracket can end later than the best root found."""
    best: tuple[float, Body, AspectType] | None = None
    for b in sorted(candidates, key=lambda c: c.tb, reverse=True):
        if best is not None and b.tb <= best[0]:
            break

        def f(t: float, b: _Bracket = b) -> tuple[float, float]:
            moon, moon_speed = sky(t, Body.MOON)
            lon, speed = sky(t, b.body)
            return signed_delta(normalize(moon - lon), b.target), moon_speed - speed

        t = solve_root(f, b.ta, b.tb, b.fa, b.fb)
        if enter < t <= leave and (best is None or t > best[0]):
            best = (t, b.body, b.aspect)
    return best
