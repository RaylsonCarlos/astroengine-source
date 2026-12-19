"""Progressed Moon timeline: sign and natal-house ingresses and progressed lunar phases
(ADR-0071).

Progressed time is a linear map of real time (``progressions.progressed_jd``), so the events
are found on the progressed ephemeris and mapped back to life. The Moon never retrogrades and
always outruns the Sun, so its longitude and its elongation from the Sun both increase: each
target between two samples is crossed exactly once and is root-solved there.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain.chart import Chart, ChartWarning, calc_options
from astroengine.domain.errors import RangeTooLargeError
from astroengine.domain.factors import LunarPhaseName, lunar_phase_name
from astroengine.domain.progressions import (
    TROPICAL_MONTH,
    TROPICAL_YEAR,
    ProgressionMethod,
    progressed_jd,
)
from astroengine.domain.transits import solve_root
from astroengine.domain.zodiac import Sign, house_of, normalize, signed_delta, zodiac_position
from astroengine.engine import Body, CalcOptions, GeoPoint

MAX_PROGRESSED_DAYS = 3660.0  # as lunations (ADR-0052)
_STEP = 1.0  # progressed days; the Moon moves at most about 15.4 degrees a day


class TimelineEvent(StrEnum):
    """What a request asks for (``events``)."""

    SIGN = "sign"
    HOUSE = "house"
    PHASE = "phase"


class EventKind(StrEnum):
    SIGN_INGRESS = "sign_ingress"
    HOUSE_INGRESS = "house_ingress"
    LUNAR_PHASE = "lunar_phase"


@dataclass(frozen=True, slots=True)
class MoonEvent:
    kind: EventKind
    jd_ut: float  # in life
    progressed_jd: float
    sign: Sign | None = None
    house: int | None = None
    phase: LunarPhaseName | None = None


@dataclass(frozen=True, slots=True)
class MoonState:
    sign: Sign
    house: int
    phase: LunarPhaseName


@dataclass(frozen=True, slots=True)
class MoonTimeline:
    method: ProgressionMethod
    at_start: MoonState
    events: tuple[MoonEvent, ...]
    warnings: tuple[ChartWarning, ...]


def life_jd(method: ProgressionMethod, natal_jd: float, progressed: float) -> float:
    """The moment in life whose progressed moment is ``progressed`` (inverse of
    ``progressed_jd``)."""
    elapsed = progressed - natal_jd
    if method is ProgressionMethod.TERTIARY:
        return natal_jd + elapsed * TROPICAL_MONTH
    if method is ProgressionMethod.MINOR:
        return natal_jd + elapsed * TROPICAL_YEAR / TROPICAL_MONTH
    return natal_jd + elapsed * TROPICAL_YEAR


def check_span(method: ProgressionMethod, natal_jd: float, start_jd: float, end_jd: float) -> None:
    span = progressed_jd(method, natal_jd, end_jd) - progressed_jd(method, natal_jd, start_jd)
    if span > MAX_PROGRESSED_DAYS:
        raise RangeTooLargeError(
            f"the period is {span:.0f} progressed days; at most {MAX_PROGRESSED_DAYS:.0f} are "
            "allowed"
        )


class _Sky:
    """Moon and Sun on the progressed ephemeris; two engine calls per sample."""

    def __init__(self, options: CalcOptions) -> None:
        self.options = options
        self.warnings: dict[str, ChartWarning] = {}

    def __call__(self, jd: float) -> tuple[float, float, float, float]:
        """Moon longitude and speed, elongation and its speed."""
        sun, sun_speed, sun_mode = engine.calc_longitude(jd, Body.SUN, self.options)
        moon, moon_speed, moon_mode = engine.calc_longitude(jd, Body.MOON, self.options)
        if engine.EphemerisMode.MOSHIER in (sun_mode, moon_mode):
            self.warnings.setdefault(
                "moshier_fallback",
                ChartWarning(
                    "moshier_fallback",
                    "Swiss Ephemeris data files unavailable for part of the period; used the "
                    "lower-precision Moshier ephemeris.",
                ),
            )
        return moon, moon_speed, normalize(moon - sun), moon_speed - sun_speed


def _crossed(a: float, b: float, targets: tuple[float, ...]) -> list[float]:
    """Targets reached in (a, a + forward distance to b], in order of crossing."""
    width = normalize(b - a)
    out = [(normalize(t - a), t) for t in targets]
    return [t for d, t in sorted(out) if 0.0 < d <= width]


def progressed_moon_timeline(
    natal: Chart,
    place: GeoPoint,
    start_jd: float,
    end_jd: float,
    method: ProgressionMethod,
    events: frozenset[TimelineEvent],
) -> MoonTimeline:
    """The progressed Moon at ``start_jd`` and its events up to ``end_jd`` (times in life).

    Raises ``engine.InvalidDateError`` for solar arc, a start before the birth or an empty
    period, and ``RangeTooLargeError`` beyond ``MAX_PROGRESSED_DAYS``.
    """
    if method is ProgressionMethod.SOLAR_ARC:
        raise engine.InvalidDateError("solar arc directions have no progressed Moon timeline")
    if start_jd < natal.jd_ut:
        raise engine.InvalidDateError("the timeline starts before the birth")
    if end_jd <= start_jd:
        raise engine.InvalidDateError("end must be after start")
    check_span(method, natal.jd_ut, start_jd, end_jd)
    sky = _Sky(calc_options(natal.settings, place))
    cusps = tuple(c.longitude for c in natal.houses.cusps)
    p_start = progressed_jd(method, natal.jd_ut, start_jd)
    p_end = progressed_jd(method, natal.jd_ut, end_jd)

    moon, _, elong, _ = sky(p_start)
    at_start = MoonState(zodiac_position(moon).sign, house_of(moon, cusps), lunar_phase_name(elong))
    signs = tuple(30.0 * i for i in range(12))
    phases = tuple(45.0 * i for i in range(8))

    found: list[MoonEvent] = []

    def add(
        kind: EventKind,
        p: float,
        sign: Sign | None = None,
        house: int | None = None,
        phase: LunarPhaseName | None = None,
    ) -> None:
        found.append(MoonEvent(kind, life_jd(method, natal.jd_ut, p), p, sign, house, phase))

    ta, a = p_start, sky(p_start)
    while ta < p_end:
        tb = min(ta + _STEP, p_end)
        b = sky(tb)
        if TimelineEvent.SIGN in events or TimelineEvent.HOUSE in events:
            targets = (signs if TimelineEvent.SIGN in events else ()) + (
                cusps if TimelineEvent.HOUSE in events else ()
            )
            for target in dict.fromkeys(_crossed(a[0], b[0], targets)):
                p = _root(sky, 0, target, ta, tb, a, b)
                lon = normalize(target)
                if TimelineEvent.SIGN in events and target in signs:
                    add(EventKind.SIGN_INGRESS, p, sign=zodiac_position(lon + 1e-9).sign)
                if TimelineEvent.HOUSE in events and target in cusps:
                    add(EventKind.HOUSE_INGRESS, p, house=cusps.index(target) + 1)
        if TimelineEvent.PHASE in events:
            for target in _crossed(a[2], b[2], phases):
                p = _root(sky, 2, target, ta, tb, a, b)
                add(EventKind.LUNAR_PHASE, p, phase=lunar_phase_name(target + 1e-9))
        ta, a = tb, b
    order = list(EventKind)
    found.sort(key=lambda e: (e.progressed_jd, order.index(e.kind)))
    return MoonTimeline(method, at_start, tuple(found), tuple(sky.warnings.values()))


def _root(
    sky: _Sky,
    index: int,
    target: float,
    ta: float,
    tb: float,
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    """When the angle ``index`` of ``sky`` (0: Moon, 2: elongation) reaches ``target``."""

    def f(t: float) -> tuple[float, float]:
        s = sky(t)
        return signed_delta(s[index], target), s[index + 1]

    return solve_root(f, ta, tb, signed_delta(a[index], target), signed_delta(b[index], target))
