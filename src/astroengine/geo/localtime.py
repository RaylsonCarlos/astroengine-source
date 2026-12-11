"""Wall-clock birth time -> UTC instant, resolving DST gaps and overlaps (ADR-0008).

Never rejects a time only because it is ambiguous or nonexistent: it picks the documented
interpretation and says so in ``warnings``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from datetime import timezone as fixed_offset
from enum import StrEnum

from astroengine.geo.timezones import zone

# tzdb is authoritative only from 1970; earlier rules are best effort (references/timezones.md).
TZDB_RELIABLE_FROM_YEAR = 1970


class TimeSource(StrEnum):
    EXPLICIT_OFFSET = "explicit_offset"  # the client gave the offset: used as is
    TIMEZONE = "timezone"  # derived from the place's IANA zone


@dataclass(frozen=True, slots=True)
class TimeWarning:
    code: str
    message: str
    # Both UTC offsets in play, for ambiguous_local_time / nonexistent_local_time.
    offsets: tuple[timedelta, ...] = ()


@dataclass(frozen=True, slots=True)
class ResolvedTime:
    utc: datetime  # aware, UTC
    local: datetime  # aware, the wall-clock time as interpreted (offset attached)
    utc_offset: timedelta
    timezone: str | None  # IANA zone used; None when the client gave an explicit offset
    source: TimeSource
    warnings: tuple[TimeWarning, ...]


def resolve_local_time(
    local: datetime,
    timezone: str | None = None,
    *,
    utc_offset: timedelta | None = None,
    fold: int | None = None,
) -> ResolvedTime:
    """Resolve a birth time to a UTC instant (ADR-0008).

    1. An aware ``local`` or an explicit ``utc_offset`` wins, as is.
    2. Otherwise ``local`` is wall-clock time in the IANA ``timezone``:
       overlap -> first occurrence (``fold=0``) unless the client sends ``fold``, warning
       ``ambiguous_local_time``; gap -> offset in effect before the transition (``fold=0``),
       warning ``nonexistent_local_time``.
    3. Zone-derived times before 1970 add ``timezone_history_uncertain``.
    """
    if local.tzinfo is not None and local.utcoffset() is not None:
        return _explicit(local)
    if utc_offset is not None:
        if not timedelta(hours=-24) < utc_offset < timedelta(hours=24):
            raise ValueError("utc_offset must be strictly between -24 and +24 hours")
        return _explicit(local.replace(tzinfo=fixed_offset(utc_offset)))
    if timezone is None:
        raise ValueError("a naive local time needs a timezone or an explicit utc_offset")
    if fold not in (None, 0, 1):
        raise ValueError("fold must be 0 or 1")

    tz = zone(timezone)
    naive = local.replace(tzinfo=None)
    first = naive.replace(tzinfo=tz, fold=0)
    second = naive.replace(tzinfo=tz, fold=1)
    chosen = naive.replace(tzinfo=tz, fold=fold or 0)
    offset_first, offset_second = first.utcoffset(), second.utcoffset()
    assert offset_first is not None and offset_second is not None

    warnings: list[TimeWarning] = []
    if offset_first != offset_second:
        offsets = (offset_first, offset_second)
        # In a gap the wall time does not survive a round trip through UTC.
        if first.astimezone(UTC).astimezone(tz).replace(tzinfo=None) != naive:
            warnings.append(
                TimeWarning(
                    "nonexistent_local_time",
                    f"{naive.isoformat()} does not exist in {timezone} (clocks moved forward); "
                    f"interpreted with UTC offset {_fmt(chosen.utcoffset())}.",
                    offsets,
                )
            )
        elif fold is None:
            warnings.append(
                TimeWarning(
                    "ambiguous_local_time",
                    f"{naive.isoformat()} occurs twice in {timezone} (clocks moved back); "
                    f"used the first occurrence, UTC offset {_fmt(offset_first)}. "
                    "Send fold=1 for the second.",
                    offsets,
                )
            )
    if naive.year < TZDB_RELIABLE_FROM_YEAR:
        warnings.append(
            TimeWarning(
                "timezone_history_uncertain",
                f"Time zone rules for {timezone} before {TZDB_RELIABLE_FROM_YEAR} may be "
                "inaccurate; send an explicit utc_offset if you know it.",
            )
        )

    offset = chosen.utcoffset()
    assert offset is not None
    return ResolvedTime(
        utc=chosen.astimezone(UTC),
        local=naive.replace(tzinfo=fixed_offset(offset)),
        utc_offset=offset,
        timezone=timezone,
        source=TimeSource.TIMEZONE,
        warnings=tuple(warnings),
    )


def _explicit(aware: datetime) -> ResolvedTime:
    offset = aware.utcoffset()
    assert offset is not None
    return ResolvedTime(
        utc=aware.astimezone(UTC),
        local=aware,
        utc_offset=offset,
        timezone=None,
        source=TimeSource.EXPLICIT_OFFSET,
        warnings=(),
    )


def _fmt(offset: timedelta | None) -> str:
    assert offset is not None
    sign = "-" if offset < timedelta(0) else "+"
    total = abs(int(offset.total_seconds()))
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{sign}{hours:02d}:{minutes:02d}" + (f":{seconds:02d}" if seconds else "")
