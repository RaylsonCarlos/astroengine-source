"""Time lords: firdaria and zodiacal releasing (ADR-0065)."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo
from astroengine.api.v1.common import (
    ChartOptions,
    Instant,
    LocationInfo,
    Natal,
    OptionsOut,
    Subject,
    TimeInfo,
    WarningOut,
    ZodiacPoint,
    check_year,
    natal,
    options_fields,
    warnings_out,
)
from astroengine.api.v1.profections import birthday_starts
from astroengine.domain import profections as prof
from astroengine.domain import timelords as tl

router = APIRouter(tags=["time lords"])

_BIRTH = {"datetime": "1991-02-27T08:00:00", "location": {"city": "Recife", "country": "BR"}}
_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"description": "Invalid request, ambiguous or unknown location, bad date"}
}
_YEAR = 365.2422  # days, for the default releasing span (ADR-0065)
DEFAULT_SPAN_YEARS = 100


def _local(value: dt.datetime | None, n: Natal) -> tuple[geo.ResolvedTime | None, float | None]:
    """A request datetime: naive is wall-clock time at the birth place."""
    if value is None:
        return None, None
    resolved = geo.resolve_local_time(value, n.located.zone)
    return resolved, engine.julian_day_ut(resolved.utc)


# --- firdaria ------------------------------------------------------------------------------


class FirdariaRequest(ChartOptions, Subject):
    year_start: prof.YearStart = Field(
        default=prof.YearStart.SOLAR_RETURN,
        description="When each year of life begins: solar_return or birthday (as profections)",
    )
    nocturnal_nodes: tl.NocturnalNodes = Field(
        default=tl.NocturnalNodes.END,
        description="Night charts: the nodal periods at the end (default) or after Mars",
    )
    at: dt.datetime | None = Field(
        default=None,
        description="Mark the periods in force at this moment; naive = wall-clock time at the "
        "birth place",
        examples=["2026-12-12T12:00:00"],
    )

    @field_validator("at")
    @classmethod
    def _supported_dates(cls, value: dt.datetime | None) -> dt.datetime | None:
        return None if value is None else check_year(value)


class FirdariaSettings(OptionsOut):
    year_start: prof.YearStart
    nocturnal_nodes: tl.NocturnalNodes


class SubPeriodOut(BaseModel):
    lord: domain.ChartPoint
    start: Instant
    end: Instant


class FirdariaPeriodOut(BaseModel):
    lord: domain.ChartPoint
    start: Instant
    end: Instant
    years: int
    sub_periods: list[SubPeriodOut] = Field(description="Seven for a planet; none for a node")


class FirdariaCurrentOut(BaseModel):
    lord: domain.ChartPoint
    sub_lord: domain.ChartPoint | None = Field(description="null during a nodal period")


class FirdariaResponse(BaseModel):
    settings: FirdariaSettings
    time: TimeInfo
    location: LocationInfo
    sect: domain.SectName
    periods: list[FirdariaPeriodOut]
    current: FirdariaCurrentOut | None = Field(description="At `at`; null without it")
    warnings: list[WarningOut]


FIRDARIA_EXAMPLES: dict[str, Any] = {
    "firdaria": {
        "summary": "Firdaria, with the periods in force at a date",
        "value": {**_BIRTH, "at": "2026-12-12T12:00:00"},
    },
}


@dataclass(frozen=True, slots=True)
class FirdariaCalc:
    """A firdaria request resolved and computed, shared with its interpretation."""

    natal: Natal
    at: geo.ResolvedTime | None
    result: tl.Firdaria


def calc_firdaria(request: Request, body: FirdariaRequest) -> FirdariaCalc:
    settings = body.chart_settings()
    n = natal(request, body, settings)
    at, at_jd = _local(body.at, n)
    start_of: Callable[[int], float]
    if body.year_start is prof.YearStart.SOLAR_RETURN:
        start_of = prof.solar_return_starts(n.chart, n.located.point)
    else:
        start_of = birthday_starts(n)
    return FirdariaCalc(n, at, tl.calc_firdaria(n.chart, start_of, body.nocturnal_nodes, at_jd))


@router.post("/firdaria", response_model=FirdariaResponse, summary="Firdaria", responses=_ERRORS)
def firdaria(
    request: Request,
    response: Response,
    body: Annotated[FirdariaRequest, Body(openapi_examples=FIRDARIA_EXAMPLES)],
) -> FirdariaResponse:
    """The nine firdaria periods of the first 75 years (by sect), each planet's seven
    sub-periods, and, with `at`, the period and sub-period in force (ADR-0065)."""
    response.headers["Cache-Control"] = "no-store"  # birth data (ADR-0022)
    c = calc_firdaria(request, body)
    n, f = c.natal, c.result
    zone = n.located.zone
    return FirdariaResponse(
        settings=FirdariaSettings(
            **options_fields(n.chart.settings),
            year_start=body.year_start,
            nocturnal_nodes=body.nocturnal_nodes,
        ),
        time=TimeInfo.of(n.resolved, n.chart.jd_ut),
        location=LocationInfo.of(n.located),
        sect=f.sect,
        periods=[
            FirdariaPeriodOut(
                lord=p.lord,
                start=Instant.of(p.start_jd, zone),
                end=Instant.of(p.end_jd, zone),
                years=p.years,
                sub_periods=[
                    SubPeriodOut(
                        lord=s.lord,
                        start=Instant.of(s.start_jd, zone),
                        end=Instant.of(s.end_jd, zone),
                    )
                    for s in p.sub_periods
                ],
            )
            for p in f.periods
        ],
        current=None
        if f.current is None
        else FirdariaCurrentOut(lord=f.current[0], sub_lord=f.current[1]),
        warnings=warnings_out((n.resolved,) + ((c.at,) if c.at else ()), n.chart.warnings),
    )


# --- zodiacal releasing --------------------------------------------------------------------


class ReleasingRequest(ChartOptions, Subject):
    lot: tl.ReleasingLot = Field(
        default=tl.ReleasingLot.SPIRIT, description="Release from the Lot of Spirit or Fortune"
    )
    year_days: float = Field(
        default=360.0, description="Days in a year of periods: 360 (Valens, default) or 365.25"
    )
    levels: int = Field(default=2, ge=1, le=tl.MAX_LEVEL, description="Levels to list, 1 to 4")
    start: dt.datetime | None = Field(
        default=None, description="List periods from this moment; default the birth"
    )
    end: dt.datetime | None = Field(
        default=None, description="List periods up to this moment; default 100 years after birth"
    )
    at: dt.datetime | None = Field(
        default=None,
        description="Mark the periods in force at this moment; naive datetimes are wall-clock "
        "time at the birth place",
        examples=["2026-12-12T12:00:00"],
    )

    @field_validator("start", "end", "at")
    @classmethod
    def _supported_dates(cls, value: dt.datetime | None) -> dt.datetime | None:
        return None if value is None else check_year(value)

    @field_validator("year_days")
    @classmethod
    def _known_year(cls, value: float) -> float:
        if value not in tl.YEAR_DAYS:
            raise ValueError("year_days must be 360 or 365.25")
        return value

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.start is not None and self.end is not None:
            aware = self.start.tzinfo is not None, self.end.tzinfo is not None
            if aware[0] == aware[1] and self.end <= self.start:
                raise ValueError("end must be after start")
        return self


class ReleasingSettings(OptionsOut):
    lot: tl.ReleasingLot
    year_days: float
    levels: int


class LotPositionOut(ZodiacPoint):
    name: tl.ReleasingLot


class ReleasingPeriodOut(BaseModel):
    level: int
    sign: domain.Sign
    ruler: domain.ChartPoint = Field(description="Traditional ruler of the sign")
    start: Instant
    end: Instant
    loosing_of_bond: bool = Field(description="Jumped to the sign opposite its parent's")
    angle_from_fortune: int | None = Field(
        description="1, 4, 7 or 10 when the sign is angular to Fortune's (peak periods)"
    )


class ReleasingCurrentOut(BaseModel):
    level: int
    sign: domain.Sign


class ReleasingResponse(BaseModel):
    settings: ReleasingSettings
    time: TimeInfo
    location: LocationInfo
    lot: LotPositionOut
    periods: list[ReleasingPeriodOut] = Field(description="By start, then level")
    current: list[ReleasingCurrentOut] = Field(description="One per level at `at`; [] without")
    warnings: list[WarningOut]


RELEASING_EXAMPLES: dict[str, Any] = {
    "spirit": {
        "summary": "Releasing from Spirit, two levels, periods in force at a date",
        "value": {**_BIRTH, "at": "2026-12-12T12:00:00"},
    },
    "fortune": {
        "summary": "From Fortune, three levels over five years",
        "value": {
            **_BIRTH,
            "lot": "fortune",
            "levels": 3,
            "start": "2025-01-01T00:00:00",
            "end": "2030-01-01T00:00:00",
        },
    },
}


@dataclass(frozen=True, slots=True)
class ReleasingCalc:
    """A releasing request resolved and computed, shared with its interpretation."""

    natal: Natal
    times: tuple[geo.ResolvedTime, ...]
    lot: float
    periods: tuple[tl.ReleasingPeriod, ...]
    current: tuple[tl.ReleasingPeriod, ...]


def calc_releasing(request: Request, body: ReleasingRequest) -> ReleasingCalc:
    settings = body.chart_settings()
    n = natal(request, body, settings)
    start, start_jd = _local(body.start, n)
    end, end_jd = _local(body.end, n)
    at, at_jd = _local(body.at, n)
    birth = n.chart.jd_ut
    first = birth if start_jd is None else max(start_jd, birth)
    last = birth + DEFAULT_SPAN_YEARS * _YEAR if end_jd is None else end_jd
    if last <= first:
        raise engine.InvalidDateError("the releasing period ends before it starts or the birth")
    if at_jd is not None and at_jd < birth:
        raise engine.InvalidDateError("the releasing date is before the birth")
    days = float(body.year_days)
    periods = tl.calc_releasing(n.chart, body.lot, days, body.levels, first, last)
    current: tuple[tl.ReleasingPeriod, ...] = ()
    if at_jd is not None:
        found = tl.calc_releasing(n.chart, body.lot, days, body.levels, at_jd, at_jd)
        current = tuple(p for p in found if p.start_jd <= at_jd < p.end_jd)
    times = tuple(t for t in (n.resolved, start, end, at) if t is not None)
    return ReleasingCalc(n, times, tl.lot_longitude(n.chart, body.lot), periods, current)


def releasing_settings(c: ReleasingCalc, body: ReleasingRequest) -> ReleasingSettings:
    return ReleasingSettings(
        **options_fields(c.natal.chart.settings),
        lot=body.lot,
        year_days=body.year_days,
        levels=body.levels,
    )


def lot_out(c: ReleasingCalc, body: ReleasingRequest) -> LotPositionOut:
    return LotPositionOut(
        name=body.lot, **ZodiacPoint.of(domain.zodiac_position(c.lot)).model_dump()
    )


@router.post(
    "/releasing",
    response_model=ReleasingResponse,
    summary="Zodiacal releasing",
    responses=_ERRORS,
)
def releasing(
    request: Request,
    response: Response,
    body: Annotated[ReleasingRequest, Body(openapi_examples=RELEASING_EXAMPLES)],
) -> ReleasingResponse:
    """Zodiacal releasing from the Lot of Spirit (default) or Fortune: periods by sign, each
    lasting its ruler's minor years, with sub-levels, the loosing of the bond and the peaks
    angular to Fortune (ADR-0065). Over 10 000 periods answers 422 `range-too-large`."""
    response.headers["Cache-Control"] = "no-store"
    c = calc_releasing(request, body)
    n = c.natal
    zone = n.located.zone
    return ReleasingResponse(
        settings=releasing_settings(c, body),
        time=TimeInfo.of(n.resolved, n.chart.jd_ut),
        location=LocationInfo.of(n.located),
        lot=lot_out(c, body),
        periods=[
            ReleasingPeriodOut(
                level=p.level,
                sign=p.sign,
                ruler=p.ruler,
                start=Instant.of(p.start_jd, zone),
                end=Instant.of(p.end_jd, zone),
                loosing_of_bond=p.loosing_of_bond,
                angle_from_fortune=p.angle_from_fortune,
            )
            for p in c.periods
        ],
        current=[ReleasingCurrentOut(level=p.level, sign=p.sign) for p in c.current],
        warnings=warnings_out(c.times, n.chart.warnings),
    )
