"""Solar, lunar and planetary returns, and half returns (ADR-0037, ADR-0070)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from itertools import pairwise

from astroengine import engine
from astroengine.domain.chart import Chart, ChartPoint, calc_options
from astroengine.domain.transits import solve_root
from astroengine.domain.zodiac import normalize, signed_delta
from astroengine.engine import Body, CalcOptions, GeoPoint


class ReturnBody(StrEnum):
    SUN = "sun"  # default (ADR-0037)
    MOON = "moon"
    MERCURY = "mercury"  # ADR-0070
    VENUS = "venus"
    MARS = "mars"
    JUPITER = "jupiter"
    SATURN = "saturn"
    URANUS = "uranus"

    @property
    def point(self) -> ChartPoint:
        return ChartPoint(self.value)

    @property
    def luminary(self) -> bool:
        return self in (ReturnBody.SUN, ReturnBody.MOON)


@dataclass(frozen=True, slots=True)
class ReturnPass:
    jd_ut: float
    retrograde: bool


@dataclass(frozen=True, slots=True)
class FoundReturn:
    """The pass cast (``jd_ut``) and every pass of the same return, in time order (ADR-0070)."""

    passes: tuple[ReturnPass, ...]
    index: int  # 0-based index of the pass cast

    @property
    def jd_ut(self) -> float:
        return self.passes[self.index].jd_ut


class ReturnNotFoundError(Exception):
    """No return within the body's horizon: a bug, every body up to Uranus returns in time."""


# Days between samples (shorter than any retrograde loop) and the search horizon: the longest
# gap between two returns plus a margin.
_SEARCH: dict[ReturnBody, tuple[float, float]] = {
    ReturnBody.MERCURY: (2.0, 600.0),
    ReturnBody.VENUS: (3.0, 900.0),
    ReturnBody.MARS: (4.0, 1300.0),
    ReturnBody.JUPITER: (5.0, 4800.0),
    ReturnBody.SATURN: (5.0, 11500.0),
    ReturnBody.URANUS: (10.0, 31500.0),
}
_Sample = Callable[[float], tuple[float, float]]
# A pass up to a second before ``after`` still counts: times are shown to the second, so a
# client can send a pass back as ``after`` to cast it (ADR-0070).
_ROUNDING = 1.0 / 86400.0
_GROUP_SPAN = 400.0  # days: every pass of one return lies within this of the others
_STATION_PRECISION = 1.0 / 1440.0  # one minute: stations only split the search


def find_return(
    natal: Chart, body: ReturnBody, after_jd: float, place: GeoPoint, *, half: bool = False
) -> FoundReturn:
    """The first pass at or after ``after_jd`` of ``body`` over its natal longitude (or the
    opposite point with ``half``), and the other passes of that return.

    Zodiac and observer as in ``natal.settings``; a topocentric observer stands at ``place``.
    """
    target = next(b for b in natal.bodies if b.point is body.point).position.longitude
    if half:
        target = normalize(target + 180.0)
    options = calc_options(natal.settings, place)
    engine_body = Body(body.value)
    if body.luminary:
        jd = engine.next_crossing(engine_body, target, after_jd, options)
        return FoundReturn((ReturnPass(jd, False),), 0)
    return _planet_return(engine_body, target, after_jd, options, *_SEARCH[body])


def _planet_return(
    body: Body, target: float, after_jd: float, options: CalcOptions, step: float, horizon: float
) -> FoundReturn:
    """Stations first, then at most one crossing per monotonic stretch (ADR-0070)."""

    def sample(t: float) -> tuple[float, float]:
        lon, speed, _ = engine.calc_longitude(t, body, options)
        return lon, speed

    crossings: list[ReturnPass] = []
    first_after: int | None = None
    t = after_jd - _GROUP_SPAN
    lon, speed = sample(t)
    end = after_jd + horizon + _GROUP_SPAN
    while t < end:
        tn = min(t + step, end)
        lon_n, speed_n = sample(tn)
        cuts = [(t, lon, speed)]
        if (speed > 0.0) != (speed_n > 0.0):
            ts = _station(sample, t, tn, speed)
            cuts.append((ts, *sample(ts)))
        cuts.append((tn, lon_n, speed_n))
        for (ta, la, _), (tb, lb, _) in pairwise(cuts):
            jd = _crossing(sample, target, ta, la, tb, lb)
            if jd is not None:
                crossings.append(ReturnPass(jd, sample(jd)[1] < 0.0))
                if first_after is None and jd >= after_jd - _ROUNDING:
                    first_after = len(crossings) - 1
        if first_after is not None and tn > crossings[first_after].jd_ut + _GROUP_SPAN:
            break
        t, lon, speed = tn, lon_n, speed_n
    if first_after is None:
        raise ReturnNotFoundError(f"no {body.value} return within {horizon:.0f} days")
    start, stop = _group(crossings, first_after)
    return FoundReturn(tuple(crossings[start:stop]), first_after - start)


def _station(sample: _Sample, ta: float, tb: float, speed_a: float) -> float:
    """Bisection on the speed's sign to a minute."""
    while tb - ta > _STATION_PRECISION:
        mid = (ta + tb) / 2.0
        if (sample(mid)[1] > 0.0) == (speed_a > 0.0):
            ta = mid
        else:
            tb = mid
    return (ta + tb) / 2.0


def _crossing(
    sample: _Sample, target: float, ta: float, la: float, tb: float, lb: float
) -> float | None:
    """The crossing of ``target`` in a monotonic stretch moving less than 360°, if any."""
    forward = normalize(lb - la)
    if forward <= 180.0:  # direct
        if not 0.0 < normalize(target - la) <= forward:
            return None
    elif not 0.0 < normalize(la - target) <= 360.0 - forward:  # retrograde
        return None

    def f(t: float) -> tuple[float, float]:
        lon, speed = sample(t)
        return signed_delta(lon, target), speed

    return solve_root(f, ta, tb, signed_delta(la, target), signed_delta(lb, target))


def _group(crossings: list[ReturnPass], i: int) -> tuple[int, int]:
    """The run of passes with alternating motion around ``crossings[i]`` (direct, retrograde,
    direct): passes of the same return."""
    start = i
    while start > 0 and crossings[start - 1].retrograde != crossings[start].retrograde:
        start -= 1
    stop = i + 1
    while stop < len(crossings) and crossings[stop].retrograde != crossings[stop - 1].retrograde:
        stop += 1
    return start, stop
