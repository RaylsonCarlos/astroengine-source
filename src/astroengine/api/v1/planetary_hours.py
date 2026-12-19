"""Planetary hours (ADR-0077)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Annotated, Self

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo, interpretation
from astroengine.api.v1.common import (
    MAX_YEAR,
    Instant,
    Located,
    LocationInfo,
    PlaceQuery,
    WarningOut,
    cached_json,
    locate,
    warnings_out,
)
from astroengine.api.v1.interpretation import SectionOut
from astroengine.api.v1.riseset import Disc
from astroengine.domain import planetary_hours as ph

router = APIRouter()

NO_SUNRISE_SUNSET = domain.ChartWarning(
    "no_sunrise_sunset",
    "The Sun does not rise or set at this place on this date; 06:00 and 18:00 local time were "
    "used as sunrise and sunset.",
)


class HoursQuery(PlaceQuery):
    date: dt.date = Field(description="Local calendar date at the place", examples=["2027-03-20"])
    hour_system: ph.HourSystem = Field(
        default=ph.HourSystem.SEASONAL,
        description="seasonal (twelve parts of the daylight and of the night) or equal "
        "(60 minutes from sunrise)",
    )
    disc: Disc = Disc.UPPER_LIMB
    refraction: bool = True

    @field_validator("date")
    @classmethod
    def _supported_year(cls, value: dt.date) -> dt.date:
        if value.year >= MAX_YEAR:
            raise ValueError(f"dates from year {MAX_YEAR} on are not supported")
        return value

    @model_validator(mode="after")
    def _needs_place(self) -> Self:
        if self.location() is None:
            raise ValueError("a place is required: city, geoname_id or lat/lon")
        return self


class HoursSettings(BaseModel):
    date: dt.date
    hour_system: ph.HourSystem
    disc: Disc
    refraction: bool


class HourOut(BaseModel):
    number: int = Field(description="1-24; 1-12 by day with seasonal hours")
    ruler: domain.ChartPoint
    start: Instant
    end: Instant
    daytime: bool


class HoursResponse(BaseModel):
    settings: HoursSettings
    location: LocationInfo
    day_ruler: domain.ChartPoint = Field(description="The planet of the weekday")
    sunrise: Instant
    sunset: Instant
    next_sunrise: Instant = Field(description="The planetary day ends here")
    hours: list[HourOut]
    warnings: list[WarningOut]


@dataclass(frozen=True, slots=True)
class HoursCalc:
    located: Located
    day: ph.PlanetaryDay
    warnings: list[WarningOut]

    @property
    def zone(self) -> str:
        return self.located.zone


def run(request: Request, query: HoursQuery) -> HoursCalc:
    loc = query.location()
    assert loc is not None  # checked by the query model
    located = locate(request, loc)
    day, warnings = day_of(
        located,
        query.date,
        query.hour_system,
        disc_center=query.disc is Disc.CENTER,
        refraction=query.refraction,
    )
    return HoursCalc(located, day, warnings)


def day_of(
    located: Located,
    date: dt.date,
    system: ph.HourSystem = ph.HourSystem.SEASONAL,
    *,
    disc_center: bool = False,
    refraction: bool = True,
) -> tuple[ph.PlanetaryDay, list[WarningOut]]:
    """The planetary day starting on the local ``date`` at ``located`` (ADR-0077)."""
    zone = located.zone
    midnight = dt.datetime.combine(date, dt.time())

    def at(delta: dt.timedelta) -> geo.ResolvedTime:
        return geo.resolve_local_time(midnight + delta, zone)

    hours = dt.timedelta(hours=1)
    begin, finish = at(0 * hours), at(24 * hours)
    fallback = (at(6 * hours), at(18 * hours), at(30 * hours))
    rise, set_, following = (engine.julian_day_ut(t.utc) for t in fallback)
    day = ph.planetary_hours(
        engine.julian_day_ut(begin.utc),
        engine.julian_day_ut(finish.utc),
        located.point,
        date.weekday(),
        system,
        (rise, set_, following),
        disc_center=disc_center,
        refraction=refraction,
    )
    times = (begin, finish, *fallback) if day.polar else (begin, finish)
    others = (NO_SUNRISE_SUNSET,) if day.polar else ()
    return day, warnings_out(times, others)


def hour_at(located: Located, jd_ut: float) -> tuple[ph.PlanetaryHour, list[WarningOut]]:
    """The seasonal planetary hour in force at ``jd_ut`` (ADR-0081): the planetary day starts
    at sunrise, so a moment before it belongs to the previous local date."""
    local = engine.utc_from_jd_ut(jd_ut).astimezone(geo.zone(located.zone)).date()
    for date in (local, local - dt.timedelta(days=1), local + dt.timedelta(days=1)):
        day, warnings = day_of(located, date)
        hour = next((h for h in day.hours if h.start_jd <= jd_ut < h.end_jd), None)
        if hour is not None:
            return hour, warnings
    raise AssertionError("every moment falls in some planetary day")


def _settings(query: HoursQuery) -> HoursSettings:
    return HoursSettings(
        date=query.date,
        hour_system=query.hour_system,
        disc=query.disc,
        refraction=query.refraction,
    )


@router.get(
    "/planetary-hours",
    response_model=HoursResponse,
    summary="Planetary hours",
    tags=["astronomy"],
)
def planetary_hours(
    request: Request,
    query: Annotated[HoursQuery, Query()],
    if_none_match: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Response:
    """The planetary day of a local date at a place: from sunrise to the next sunrise, the day
    ruler (the planet of the weekday) and the 24 hours in Chaldean order (ADR-0077). Without a
    sunrise or sunset, 06:00 and 18:00 local time stand in, with a warning."""
    c = run(request, query)
    d, zone = c.day, c.zone
    body = HoursResponse(
        settings=_settings(query),
        location=LocationInfo.of(c.located),
        day_ruler=d.day_ruler,
        sunrise=Instant.of(d.sunrise, zone),
        sunset=Instant.of(d.sunset, zone),
        next_sunrise=Instant.of(d.next_sunrise, zone),
        hours=[
            HourOut(
                number=h.number,
                ruler=h.ruler,
                start=Instant.of(h.start_jd, zone),
                end=Instant.of(h.end_jd, zone),
                daytime=h.daytime,
            )
            for h in d.hours
        ],
        warnings=c.warnings,
    )
    return cached_json(body, if_none_match)


class HoursInterpretationQuery(HoursQuery):
    at: dt.datetime | None = Field(
        default=None,
        description="A local date-time inside the planetary day: adds the hour in force; naive "
        "= wall-clock time at the place",
    )
    language: interpretation.Language = Field(
        default=interpretation.Language.PT_BR, description="Language of the texts"
    )


class HoursInterpretationSettings(HoursSettings):
    at: dt.datetime | None
    language: interpretation.Language


class HoursInterpretationResponse(BaseModel):
    settings: HoursInterpretationSettings
    location: LocationInfo
    sections: list[SectionOut]
    warnings: list[WarningOut]


@router.get(
    "/interpretation/planetary-hours",
    response_model=HoursInterpretationResponse,
    summary="Texts for the planetary day and hour",
    tags=["interpretation"],
)
def interpret_planetary_hours(
    request: Request,
    query: Annotated[HoursInterpretationQuery, Query()],
    if_none_match: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Response:
    """A `planetary_day` section for the day ruler and, with `at`, a `planetary_hour` section
    for the hour in force (ADR-0077). An `at` outside the planetary day answers 422."""
    c = run(request, query)
    hour = None
    times: list[WarningOut] = []
    if query.at is not None:
        if query.at.tzinfo is None:
            resolved = geo.resolve_local_time(query.at, c.zone)
            times = warnings_out((resolved,))
            jd = engine.julian_day_ut(resolved.utc)
        else:
            jd = engine.julian_day_ut(query.at.astimezone(dt.UTC))
        hour = next((h for h in c.day.hours if h.start_jd <= jd < h.end_jd), None)
        if hour is None:
            raise engine.InvalidDateError("`at` is outside the planetary day of `date`")
    sections = interpretation.interpret_planetary_hours(
        c.day, hour, interpretation.catalog(query.language)
    )
    body = HoursInterpretationResponse(
        settings=HoursInterpretationSettings(
            **_settings(query).model_dump(), at=query.at, language=query.language
        ),
        location=LocationInfo.of(c.located),
        sections=[SectionOut.of(s, c.zone) for s in sections],
        warnings=[*c.warnings, *(w for w in times if w not in c.warnings)],
    )
    return cached_json(body, if_none_match, exclude_none=True)
