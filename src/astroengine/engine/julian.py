"""Civil time -> Julian Day (UT), the time scale every engine function takes (ADR-0016)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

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


def utc_from_jd_ut(jd_ut: float) -> datetime:
    """Aware UTC ``datetime`` for a Julian Day in UT, rounded to the second (ADR-0033).

    Inverse of ``julian_day_ut``: from 1972 the result is UTC; before 1972 it is UT1 as is.
    """
    with engine_lock():
        year, month, day, hour, minute, seconds = swe.jdut1_to_utc(jd_ut, swe.GREG_CAL)
    if not 1 <= year <= 9999:
        raise InvalidDateError(f"Julian Day {jd_ut} is outside the supported calendar range")
    # Seconds can round up to 60 (or exceed it during a leap second): add them as a delta.
    return datetime(year, month, day, hour, minute, tzinfo=UTC) + timedelta(seconds=round(seconds))
