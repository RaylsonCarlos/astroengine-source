"""Rise, set, meridian transits and twilight (ADR-0041)."""

from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import Annotated, Self

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import engine, geo
from astroengine.api.v1.common import (
    MAX_YEAR,
    Instant,
    LocationInfo,
    PlaceQuery,
    WarningOut,
    cached_json,
    instant,
    locate,
    unique,
    warnings_out,
)
from astroengine.domain import riseset as rs
from astroengine.engine import Body, Twilight

router = APIRouter(tags=["astronomy"])


class RiseSetBody(StrEnum):
    SUN = "sun"
    MOON = "moon"
    MERCURY = "mercury"
    VENUS = "venus"
    MARS = "mars"
    JUPITER = "jupiter"
    SATURN = "saturn"
    URANUS = "uranus"
    NEPTUNE = "neptune"
    PLUTO = "pluto"
    CHIRON = "chiron"


class Disc(StrEnum):
    UPPER_LIMB = "upper_limb"  # default (ADR-0041)
    CENTER = "center"


class RiseSetQuery(PlaceQuery):
    date: dt.date = Field(description="Local calendar date at the place", examples=["2027-03-20"])
    bodies: list[RiseSetBody] | None = Field(
        default=None, description="Repeat the parameter; default sun and moon"
    )
    disc: Disc = Disc.UPPER_LIMB
    refraction: bool = True

    @field_validator("date")
    @classmethod
    def _supported_year(cls, value: dt.date) -> dt.date:
        if value.year > MAX_YEAR:
            raise ValueError(f"dates after year {MAX_YEAR} are not supported")
        return value

    @field_validator("bodies")
    @classmethod
    def _no_repeats(cls, value: list[RiseSetBody] | None) -> list[RiseSetBody] | None:
        return unique(value, "bodies")

    @model_validator(mode="after")
    def _needs_place(self) -> Self:
        if self.location() is None:
            raise ValueError("a place is required: city, geoname_id or lat/lon")
        return self


class RiseSetSettings(BaseModel):
    date: dt.date
    bodies: list[RiseSetBody]
    disc: Disc
    refraction: bool


class Window(BaseModel):
    start: Instant = Field(description="Local midnight starting the date")
    end: Instant = Field(description="Local midnight ending it (exclusive)")


class TwilightOut(BaseModel):
    dawn: Instant | None
    dusk: Instant | None


class TwilightsOut(BaseModel):
    civil: TwilightOut
    nautical: TwilightOut
    astronomical: TwilightOut


class BodyEventsOut(BaseModel):
    name: RiseSetBody
    rise: Instant | None
    set: Instant | None
    upper_transit: Instant | None = Field(description="Culmination")
    lower_transit: Instant | None
    always: rs.Always | None = Field(description="above/below when it neither rises nor sets")
    twilight: TwilightsOut | None = Field(default=None, description="Sun only")


class RiseSetResponse(BaseModel):
    settings: RiseSetSettings
    location: LocationInfo
    window: Window
    bodies: list[BodyEventsOut]
    warnings: list[WarningOut]


@router.get("/rise-set", response_model=RiseSetResponse, summary="Rise, set and twilight")
def rise_set(
    request: Request,
    query: Annotated[RiseSetQuery, Query()],
    if_none_match: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Response:
    """Rise, set and meridian transits during the local calendar day at the place; twilight for
    the Sun (ADR-0041)."""
    loc = query.location()
    assert loc is not None  # checked by the query model
    located = locate(request, loc)
    zone = located.zone
    midnight = dt.datetime.combine(query.date, dt.time())
    begin = geo.resolve_local_time(midnight, zone)
    finish = geo.resolve_local_time(midnight + dt.timedelta(days=1), zone)
    start, end = engine.julian_day_ut(begin.utc), engine.julian_day_ut(finish.utc)
    names = [RiseSetBody.SUN, RiseSetBody.MOON] if query.bodies is None else query.bodies
    results = rs.calc_rise_set(
        start,
        end,
        tuple(Body(n.value) for n in names),
        located.point,
        disc_center=query.disc is Disc.CENTER,
        refraction=query.refraction,
    )

    def twilight(r: rs.RiseSet) -> TwilightsOut | None:
        if r.twilight is None:
            return None
        return TwilightsOut(
            **{
                kind.value: TwilightOut(
                    dawn=instant(r.twilight[kind].dawn, zone),
                    dusk=instant(r.twilight[kind].dusk, zone),
                )
                for kind in Twilight
            }
        )

    body = RiseSetResponse(
        settings=RiseSetSettings(
            date=query.date, bodies=names, disc=query.disc, refraction=query.refraction
        ),
        location=LocationInfo.of(located),
        window=Window(start=Instant.of(start, zone), end=Instant.of(end, zone)),
        bodies=[
            BodyEventsOut(
                name=RiseSetBody(r.body.value),
                rise=instant(r.rise, zone),
                set=instant(r.set, zone),
                upper_transit=instant(r.upper_transit, zone),
                lower_transit=instant(r.lower_transit, zone),
                always=r.always,
                twilight=twilight(r),
            )
            for r in results
        ],
        warnings=warnings_out((begin, finish)),
    )
    return cached_json(body, if_none_match)
