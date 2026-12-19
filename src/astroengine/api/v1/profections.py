"""Annual profections (ADR-0058)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator

from astroengine import domain, engine, geo
from astroengine.api.v1.common import (
    ChartOptions,
    Instant,
    Located,
    Location,
    Natal,
    NatalOut,
    OptionsOut,
    Subject,
    WarningOut,
    check_year,
    locate,
    natal,
    options_fields,
    warnings_out,
)
from astroengine.domain import profections as prof

router = APIRouter(tags=["profections"])


class ProfectionsRequest(ChartOptions):
    natal: Subject
    at: dt.datetime = Field(
        description="The moment whose year of life is wanted; naive = wall-clock time at "
        "`location`",
        examples=["2026-12-12T12:00:00"],
    )
    location: Location | None = Field(
        default=None, description="Time zone of a naive `at`; default the birth place"
    )
    year_start: prof.YearStart = Field(
        default=prof.YearStart.SOLAR_RETURN,
        description="When each year of life begins: solar_return or birthday",
    )
    month_start: prof.MonthStart = Field(
        default=prof.MonthStart.EQUAL,
        description="Monthly profections (ADR-0076): equal twelfths of the year of life, or "
        "solar (the Sun reaching the natal Sun plus 30, 60... degrees)",
    )
    # Profections are read with the seven traditional rulers (ADR-0058).
    rulership: domain.Rulership = Field(
        default=domain.Rulership.TRADITIONAL,
        description="Sign rulers for the lord of the year; default traditional (ADR-0058)",
    )

    @field_validator("at")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)


class ProfectionSettings(OptionsOut):
    year_start: prof.YearStart
    month_start: prof.MonthStart


class YearOut(BaseModel):
    start: Instant
    end: Instant


class LordOut(BaseModel):
    name: domain.ChartPoint
    longitude: float = Field(description="Natal ecliptic longitude, degrees [0, 360)")
    sign: domain.Sign
    degree_in_sign: float
    house: int = Field(description="Natal house in the chart's house system")
    retrograde: bool
    dignities: list[domain.Dignity]


class MonthOut(BaseModel):
    """The month of the year of life (ADR-0076)."""

    number: int = Field(description="1-12; the first month has the year's sign")
    start: Instant
    end: Instant
    profected_sign: domain.Sign
    house: int = Field(description="Whole signs from the Ascendant")
    lord: LordOut = Field(description="Lord of the month: the ruler of its sign")


def lord_out(lord: domain.BodyResult) -> LordOut:
    return LordOut(
        name=lord.point,
        longitude=lord.position.longitude,
        sign=lord.position.sign,
        degree_in_sign=lord.position.degree_in_sign,
        house=lord.house,
        retrograde=lord.retrograde,
        dignities=list(lord.dignities),
    )


class ProfectionsResponse(BaseModel):
    settings: ProfectionSettings
    natal: NatalOut
    at: Instant
    age: int = Field(description="Completed years of life at `at`")
    year: YearOut = Field(description="The year of life `at` falls in")
    profected_sign: domain.Sign
    house: int = Field(description="Activated house, whole signs from the Ascendant")
    lord: LordOut = Field(description="Lord of the year: the ruler of the profected sign")
    natal_points_in_sign: list[domain.ChartPoint]
    month: MonthOut = Field(description="The month of the year `at` falls in (ADR-0076)")
    warnings: list[WarningOut]


EXAMPLES: dict[str, Any] = {
    "year": {
        "summary": "The profection of a date",
        "value": {
            "natal": {
                "datetime": "1991-02-27T08:00:00",
                "location": {"city": "Recife", "country": "BR"},
            },
            "at": "2026-12-12T12:00:00",
        },
    },
}


def birthday_starts(n: Natal) -> Callable[[int], float]:
    """Start of year of life ``k``: the birth's wall-clock time ``k`` years later (ADR-0058).

    29 February becomes 28 February in common years; a birth given with an explicit offset keeps
    it, otherwise the birth place's time zone rules apply.
    """
    local = n.resolved.local.replace(tzinfo=None)
    offset = n.resolved.utc_offset if n.resolved.timezone is None else None

    @cache
    def start(k: int) -> float:
        if k == 0:
            return n.chart.jd_ut
        year = local.year + k
        try:
            moment = local.replace(year=year)
        except ValueError:  # 29 February
            moment = local.replace(year=year, day=28)
        if year > 2999:
            raise engine.InvalidDateError("the profection year is beyond 2999")
        resolved = geo.resolve_local_time(moment, n.located.zone, utc_offset=offset)
        return engine.julian_day_ut(resolved.utc)

    return start


@dataclass(frozen=True, slots=True)
class ProfectionCalc:
    """A profection resolved and computed, shared with its interpretation."""

    natal: Natal
    at: geo.ResolvedTime
    located: Located
    profection: prof.Profection
    month: prof.ProfectedMonth


def calc(request: Request, body: ProfectionsRequest) -> ProfectionCalc:
    """Resolve and compute a profection; shared with its interpretation."""
    settings = body.chart_settings()
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    at = geo.resolve_local_time(body.at, located.zone)
    if body.year_start is prof.YearStart.SOLAR_RETURN:
        start_of = prof.solar_return_starts(n.chart, n.located.point)
    else:
        start_of = birthday_starts(n)
    at_jd = engine.julian_day_ut(at.utc)
    p = prof.calc_profection(n.chart, at_jd, start_of, settings.rulership)
    m = prof.calc_month(n.chart, p, at_jd, body.month_start, settings.rulership, n.located.point)
    return ProfectionCalc(n, at, located, p, m)


@router.post("/profections", response_model=ProfectionsResponse, summary="Annual profections")
def profections(
    request: Request,
    response: Response,
    body: Annotated[ProfectionsRequest, Body(openapi_examples=EXAMPLES)],
) -> ProfectionsResponse:
    """The year of life a date falls in, its profected sign and house (whole signs from the
    Ascendant) and the lord of the year, with the lord's natal position."""
    response.headers["Cache-Control"] = "no-store"
    c = calc(request, body)
    n, at, located, p = c.natal, c.at, c.located, c.profection
    m = c.month
    zone = located.zone
    return ProfectionsResponse(
        settings=ProfectionSettings(
            **options_fields(n.chart.settings),
            year_start=body.year_start,
            month_start=body.month_start,
        ),
        natal=n.out(),
        at=Instant.of(engine.julian_day_ut(at.utc), zone),
        age=p.age,
        year=YearOut(start=Instant.of(p.start_jd, zone), end=Instant.of(p.end_jd, zone)),
        profected_sign=p.sign,
        house=p.house,
        lord=lord_out(p.lord_body),
        natal_points_in_sign=list(p.natal_points),
        month=MonthOut(
            number=m.number,
            start=Instant.of(m.start_jd, zone),
            end=Instant.of(m.end_jd, zone),
            profected_sign=m.sign,
            house=m.house,
            lord=lord_out(m.lord_body),
        ),
        warnings=warnings_out((n.resolved, at), n.chart.warnings),
    )
