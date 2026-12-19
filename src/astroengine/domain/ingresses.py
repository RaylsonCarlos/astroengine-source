"""Ingresses of a body into signs (ADR-0085)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from astroengine import engine
from astroengine.domain.chart import ChartPoint, ChartWarning
from astroengine.domain.errors import RangeTooLargeError
from astroengine.domain.zodiac import Sign
from astroengine.engine import CalcOptions

MAX_DAYS = 3660.0
MAX_CHARTS = 60
BODIES = (
    ChartPoint.SUN,
    ChartPoint.MOON,
    ChartPoint.MERCURY,
    ChartPoint.VENUS,
    ChartPoint.MARS,
    ChartPoint.JUPITER,
    ChartPoint.SATURN,
    ChartPoint.URANUS,
    ChartPoint.NEPTUNE,
    ChartPoint.PLUTO,
)
CARDINAL = (Sign.ARIES, Sign.CANCER, Sign.LIBRA, Sign.CAPRICORN)
_SIGNS = tuple(Sign)
_PRECISION = 1.0 / 86400.0


@dataclass(frozen=True, slots=True)
class Ingress:
    body: ChartPoint
    jd_ut: float
    sign: Sign  # the sign entered
    retrograde: bool  # entered moving backward


def check_range(start_jd: float, end_jd: float) -> None:
    if end_jd < start_jd:
        raise ValueError("end must not be before start")
    if end_jd - start_jd > MAX_DAYS:
        raise RangeTooLargeError(
            f"the period is {end_jd - start_jd:.0f} days; at most {MAX_DAYS:.0f} days are allowed"
        )


def find_ingresses(
    body: ChartPoint,
    start_jd: float,
    end_jd: float,
    signs: Sequence[Sign],
    options: CalcOptions,
) -> tuple[tuple[Ingress, ...], tuple[ChartWarning, ...]]:
    """Every entry of ``body`` into one of ``signs`` in [start_jd, end_jd], in time order."""
    check_range(start_jd, end_jd)
    options = CalcOptions(zodiac=options.zodiac, ayanamsa=options.ayanamsa)
    target = engine.Body(body.value)
    moshier = False

    def sign_at(t: float) -> tuple[int, float]:
        nonlocal moshier
        lon, speed, mode = engine.calc_longitude(t, target, options)
        moshier = moshier or mode is engine.EphemerisMode.MOSHIER
        return min(int(lon // 30.0), 11), speed

    step = 0.25 if body is ChartPoint.MOON else 1.0
    wanted = set(signs)
    found: list[Ingress] = []
    ta = start_jd
    sa, _ = sign_at(ta)
    for i in range(1, math.ceil((end_jd - start_jd) / step) + 1):
        tb = min(start_jd + i * step, end_jd)
        sb, _ = sign_at(tb)
        if sb != sa:
            lo, hi = ta, tb
            while hi - lo > _PRECISION:
                mid = (lo + hi) / 2.0
                if sign_at(mid)[0] == sa:
                    lo = mid
                else:
                    hi = mid
            entered, speed = sign_at(hi)
            if _SIGNS[entered] in wanted:
                found.append(Ingress(body, hi, _SIGNS[entered], speed < 0.0))
        ta, sa = tb, sb
    warnings = (
        (
            ChartWarning(
                "moshier_fallback",
                "Swiss Ephemeris data files unavailable for part of the period; used the "
                "lower-precision Moshier ephemeris.",
            ),
        )
        if moshier
        else ()
    )
    return tuple(found), warnings
