"""New and full moons (optionally quarters) over a period (ADR-0052)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain import eclipses as ecl
from astroengine.domain.chart import ChartWarning
from astroengine.domain.errors import RangeTooLargeError
from astroengine.domain.transits import solve_root
from astroengine.domain.zodiac import (
    ZodiacPosition,
    house_of,
    normalize,
    signed_delta,
    zodiac_position,
)
from astroengine.engine import Body, CalcOptions

MAX_DAYS = 3660.0  # as the transit search (ADR-0035, ADR-0052)
ECLIPSE_WINDOW = 1.0  # days between a lunation and an eclipse maximum (ADR-0052)
_STEP = 1.0  # the elongation grows 10-16 degrees a day: one target at most per step


class LunationPhase(StrEnum):
    NEW = "new"
    FIRST_QUARTER = "first_quarter"
    FULL = "full"
    LAST_QUARTER = "last_quarter"

    @property
    def elongation(self) -> float:
        """Moon minus Sun at the exact phase."""
        return _ELONGATIONS[self]


_ELONGATIONS = {
    LunationPhase.NEW: 0.0,
    LunationPhase.FIRST_QUARTER: 90.0,
    LunationPhase.FULL: 180.0,
    LunationPhase.LAST_QUARTER: 270.0,
}
DEFAULT_PHASES = (LunationPhase.NEW, LunationPhase.FULL)
_ECLIPSE_KIND = {
    LunationPhase.NEW: ecl.EclipseKind.SOLAR,
    LunationPhase.FULL: ecl.EclipseKind.LUNAR,
}


@dataclass(frozen=True, slots=True)
class Lunation:
    phase: LunationPhase
    jd_ut: float
    position: ZodiacPosition  # the Moon's
    natal_house: int | None  # with natal cusps only
    eclipse: bool  # an eclipse of the matching kind within a day (new and full only)


class _Elongation:
    """Moon minus Sun and its rate; two engine calls (and locks) per sample (ADR-0035)."""

    def __init__(self, options: CalcOptions) -> None:
        self.options = options
        self.warnings: dict[str, ChartWarning] = {}

    def __call__(self, jd_ut: float) -> tuple[float, float, float]:
        """Elongation, its speed and the Moon's longitude at ``jd_ut``."""
        sun, sun_speed, sun_mode = engine.calc_longitude(jd_ut, Body.SUN, self.options)
        moon, moon_speed, moon_mode = engine.calc_longitude(jd_ut, Body.MOON, self.options)
        if engine.EphemerisMode.MOSHIER in (sun_mode, moon_mode):
            self.warnings.setdefault(
                "moshier_fallback",
                ChartWarning(
                    "moshier_fallback",
                    "Swiss Ephemeris data files unavailable for part of the period; used the "
                    "lower-precision Moshier ephemeris.",
                ),
            )
        return normalize(moon - sun), moon_speed - sun_speed, moon


def check_range(start_jd: float, end_jd: float) -> None:
    if end_jd - start_jd > MAX_DAYS:
        raise RangeTooLargeError(
            f"the period is {end_jd - start_jd:.0f} days; at most {MAX_DAYS:.0f} days are allowed"
        )


def find_lunations(
    start_jd: float,
    end_jd: float,
    phases: Sequence[LunationPhase],
    options: CalcOptions,
    natal_cusps: tuple[float, ...] | None = None,
) -> tuple[tuple[Lunation, ...], tuple[ChartWarning, ...]]:
    """Exact lunations of ``phases`` in (start_jd, end_jd], in time order, to one second."""
    check_range(start_jd, end_jd)
    if end_jd <= start_jd:
        raise ValueError("end must be after start")
    sample = _Elongation(options)
    found: list[tuple[LunationPhase, float, float]] = []  # phase, time, Moon longitude
    ta = start_jd
    ea, _, _ = sample(ta)
    for i in range(1, max(1, math.ceil((end_jd - start_jd) / _STEP)) + 1):
        tb = min(start_jd + i * _STEP, end_jd)
        eb, _, _ = sample(tb)
        arc = normalize(eb - ea)
        for phase in phases:
            target = phase.elongation
            if 0.0 < normalize(target - ea) <= arc:

                def f(t: float, target: float = target) -> tuple[float, float]:
                    e, speed, _ = sample(t)
                    return signed_delta(e, target), speed

                t = solve_root(f, ta, tb, signed_delta(ea, target), signed_delta(eb, target))
                found.append((phase, t, sample(t)[2]))
        ta, ea = tb, eb
    found.sort(key=lambda item: item[1])

    eclipses = _eclipse_maxima(start_jd, end_jd, {p for p, *_ in found}, options)
    out = tuple(
        Lunation(
            phase=phase,
            jd_ut=t,
            position=zodiac_position(moon),
            natal_house=None if natal_cusps is None else house_of(moon, natal_cusps),
            eclipse=phase in _ECLIPSE_KIND
            and any(abs(m - t) <= ECLIPSE_WINDOW for m in eclipses[_ECLIPSE_KIND[phase]]),
        )
        for phase, t, moon in found
    )
    return out, tuple(sample.warnings.values())


def _eclipse_maxima(
    start_jd: float, end_jd: float, phases: set[LunationPhase], options: CalcOptions
) -> dict[ecl.EclipseKind, list[float]]:
    kinds = frozenset(_ECLIPSE_KIND[p] for p in phases if p in _ECLIPSE_KIND)
    maxima: dict[ecl.EclipseKind, list[float]] = {k: [] for k in ecl.EclipseKind}
    if kinds:
        window = ECLIPSE_WINDOW
        found, _ = ecl.find_eclipses(start_jd - window, end_jd + window, kinds, None, options)
        for e in found:
            maxima[e.kind].append(e.details.maximum)
    return maxima
