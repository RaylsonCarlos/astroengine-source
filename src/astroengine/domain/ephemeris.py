"""Body positions over a period at a fixed step (ADR-0039)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from astroengine import engine
from astroengine.domain.chart import ChartPoint, ChartSettings, ChartWarning, calc_points
from astroengine.domain.errors import RangeTooLargeError

MAX_ROWS = 1000


@dataclass(frozen=True, slots=True)
class EphemerisRow:
    jd_ut: float
    positions: tuple[tuple[ChartPoint, engine.BodyPosition], ...]


def row_count(start_jd: float, end_jd: float, step_days: float) -> int:
    """Rows at start, start + step, … up to and including end (with float slack)."""
    return math.floor((end_jd - start_jd) / step_days + 1e-9) + 1


def calc_ephemeris(
    start_jd: float,
    end_jd: float,
    step_days: float,
    points: tuple[ChartPoint, ...],
    settings: ChartSettings,
) -> tuple[tuple[EphemerisRow, ...], tuple[ChartWarning, ...]]:
    """Geocentric rows; warnings deduplicated over the rows (ADR-0039)."""
    count = row_count(start_jd, end_jd, step_days)
    if count > MAX_ROWS:
        raise RangeTooLargeError(
            f"{count} rows requested; at most {MAX_ROWS}: use a longer step or a shorter period"
        )
    options = engine.CalcOptions(zodiac=settings.zodiac, ayanamsa=settings.ayanamsa)
    rows: list[EphemerisRow] = []
    warnings: dict[str, ChartWarning] = {}
    for i in range(count):
        jd = start_jd + i * step_days
        positions, row_warnings = calc_points(jd, points, options, settings)
        rows.append(EphemerisRow(jd, positions))
        for w in row_warnings:
            warnings.setdefault(w.code, w)
    return tuple(rows), tuple(warnings.values())
