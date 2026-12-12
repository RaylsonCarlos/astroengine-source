"""Solar and lunar returns (ADR-0037)."""

from __future__ import annotations

from enum import StrEnum

from astroengine import engine
from astroengine.domain.chart import Chart, ChartPoint, calc_options
from astroengine.engine import Body, GeoPoint


class ReturnBody(StrEnum):
    SUN = "sun"  # default (ADR-0037)
    MOON = "moon"


_BODIES = {
    ReturnBody.SUN: (ChartPoint.SUN, Body.SUN),
    ReturnBody.MOON: (ChartPoint.MOON, Body.MOON),
}


def find_return(natal: Chart, body: ReturnBody, after_jd: float, place: GeoPoint) -> float:
    """First Julian Day (UT) at or after ``after_jd`` when ``body`` is back at its natal longitude.

    Zodiac and observer as in ``natal.settings``; a topocentric observer stands at ``place``.
    """
    point, engine_body = _BODIES[body]
    target = next(b for b in natal.bodies if b.point is point).position.longitude
    return engine.next_crossing(engine_body, target, after_jd, calc_options(natal.settings, place))
