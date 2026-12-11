"""Civil time -> Julian Day (UT), the time scale every engine function takes (ADR-0016)."""

from __future__ import annotations

from datetime import UTC, datetime

import swisseph as swe

from astroengine.engine.core import EngineError, engine_lock


class InvalidDateError(EngineError):
    """The date cannot be converted (outside the calendar range Swiss Ephemeris accepts)."""


def julian_day_ut(moment: datetime) -> float:
    """Julian Day in UT1 for an aware ``datetime``.

    Uses ``swe_utc_to_jd``: from 1972 it treats the input as UTC (leap seconds known to the
    library) and adds the tabulated UT1-UTC (< 0.9 s); before 1972 the input is taken as UT1.
    Naive datetimes are rejected: the caller must resolve the time zone first (ADR-0008).
    """
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("julian_day_ut needs an aware datetime; resolve the time zone first")
    utc = moment.astimezone(UTC)
    seconds = utc.second + utc.microsecond / 1e6
    with engine_lock():
        try:
            _, jd_ut = swe.utc_to_jd(
                utc.year, utc.month, utc.day, utc.hour, utc.minute, seconds, swe.GREG_CAL
            )
        except swe.Error as exc:
            raise InvalidDateError(str(exc)) from exc
    return float(jd_ut)
