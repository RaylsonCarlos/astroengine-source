"""Electional search (ADR-0083)."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo
from astroengine.api.v1.common import (
    ChartOptions,
    DignityOptions,
    DignitySettingsOut,
    Instant,
    Location,
    LocationInfo,
    OptionsOut,
    WarningOut,
    check_year,
    locate,
    options_fields,
    unique,
    warnings_out,
)
from astroengine.api.v1.planetary_hours import day_of
from astroengine.domain import electional as el
from astroengine.domain import void_of_course as vc
from astroengine.domain.planetary_hours import PlanetaryHour
from astroengine.engine import HouseSystem

router = APIRouter(tags=["electional"])

HOUR_RULERS = (
    domain.ChartPoint.SUN,
    domain.ChartPoint.MOON,
    domain.ChartPoint.MERCURY,
    domain.ChartPoint.VENUS,
    domain.ChartPoint.MARS,
    domain.ChartPoint.JUPITER,
    domain.ChartPoint.SATURN,
)


class ElectionalRequest(DignityOptions, ChartOptions):
    location: Location
    start: dt.datetime = Field(
        description="Without an offset: wall-clock time at the place (ADR-0008)",
        examples=["2027-01-01T00:00:00"],
    )
    end: dt.datetime = Field(description=f"After start, at most {el.MAX_DAYS:.0f} days later")
    step_minutes: int = Field(
        default=10, ge=1, le=60, description="Sampling step; edges are refined to the minute"
    )
    criteria: list[el.Criterion] = Field(
        default_factory=lambda: list(el.DEFAULT_CRITERIA),
        description="Conditions that must all hold; [] with a filter searches by the filter",
    )
    ascendant_signs: list[domain.Sign] = Field(
        default_factory=list, description="Rising signs allowed; empty: any"
    )
    hour_rulers: list[domain.ChartPoint] = Field(
        default_factory=list,
        description="Planetary hour rulers allowed (seasonal hours); empty: any",
    )
    void_definition: vc.VoidDefinition = Field(
        default=vc.VoidDefinition.TRADITIONAL,
        description="Planets whose aspects end a void Moon (moon_not_void)",
    )
    house_system: HouseSystem = HouseSystem.REGIOMONTANUS
    rulership: domain.Rulership = domain.Rulership.TRADITIONAL

    @field_validator("start", "end")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @field_validator("criteria", "ascendant_signs", "hour_rulers")
    @classmethod
    def _no_repeats(cls, value: list[Any]) -> list[Any]:
        unique(value, "list items")
        return value

    @field_validator("hour_rulers")
    @classmethod
    def _planets(cls, value: list[domain.ChartPoint]) -> list[domain.ChartPoint]:
        if any(p not in HOUR_RULERS for p in value):
            raise ValueError("hour rulers are the seven planets from the Sun to Saturn")
        return value

    @model_validator(mode="after")
    def _something_to_search(self) -> Self:
        if not (self.criteria or self.ascendant_signs or self.hour_rulers):
            raise ValueError("give at least one criterion, ascendant sign or hour ruler")
        return self


class ElectionalSettings(DignitySettingsOut, OptionsOut):
    step_minutes: int
    criteria: list[el.Criterion]
    ascendant_signs: list[domain.Sign]
    hour_rulers: list[domain.ChartPoint]
    void_definition: vc.VoidDefinition


class WindowOut(BaseModel):
    start: Instant
    end: Instant
    minutes: float
    clipped_start: bool = Field(description="Already holding at the range start")
    clipped_end: bool = Field(description="Still holding at the range end")


class ElectionalResponse(BaseModel):
    settings: ElectionalSettings
    location: LocationInfo
    start: Instant
    end: Instant
    windows: list[WindowOut]
    warnings: list[WarningOut]


def _jd(value: dt.datetime, zone: str) -> tuple[float, geo.ResolvedTime | None]:
    if value.tzinfo is not None:
        return engine.julian_day_ut(value.astimezone(dt.UTC)), None
    resolved = geo.resolve_local_time(value, zone)
    return engine.julian_day_ut(resolved.utc), resolved


EXAMPLES: dict[str, Any] = {
    "default": {
        "summary": "A week in Recife with the default Moon conditions",
        "value": {
            "location": {"lat": -8.05, "lon": -34.9},
            "start": "2027-01-04T08:00:00",
            "end": "2027-01-11T20:00:00",
        },
    },
    "benefics": {
        "summary": "A benefic angular, malefics out of the angles, a Jupiter or Venus hour",
        "value": {
            "location": {"lat": -23.55, "lon": -46.63},
            "start": "2027-01-01T00:00:00",
            "end": "2027-01-31T00:00:00",
            "criteria": ["moon_not_void", "benefic_angular", "malefics_not_angular"],
            "hour_rulers": ["jupiter", "venus"],
        },
    },
}


@router.post("/electional/search", response_model=ElectionalResponse, summary="Electional search")
def electional_search(
    request: Request,
    response: Response,
    body: Annotated[ElectionalRequest, Body(openapi_examples=EXAMPLES)],
) -> ElectionalResponse:
    """Windows of the range in which every criterion and filter holds, edges to the minute
    (ADR-0083). At most 31 days; Regiomontanus houses and traditional rulers by default."""
    response.headers["Cache-Control"] = "no-store"
    located = locate(request, body.location)
    zone = located.zone
    start, start_time = _jd(body.start, zone)
    end, end_time = _jd(body.end, zone)
    if end <= start:
        raise engine.InvalidDateError("end must be after start")
    el.check_range(start, end)
    settings = body.chart_settings()
    options = engine.CalcOptions(zodiac=settings.zodiac, ayanamsa=settings.ayanamsa)
    voids: tuple[vc.VoidPeriod, ...] = ()
    extra: tuple[domain.ChartWarning, ...] = ()
    if el.Criterion.MOON_NOT_VOID in body.criteria:
        voids, extra = vc.find_void_periods(start, end, body.void_definition, options)
    hours: list[PlanetaryHour] = []
    day_warnings: list[WarningOut] = []
    if body.hour_rulers:
        local = engine.utc_from_jd_ut(start).astimezone(geo.zone(zone)).date()
        last = engine.utc_from_jd_ut(end).astimezone(geo.zone(zone)).date()
        date = local - dt.timedelta(days=1)
        while date <= last:
            day, w = day_of(located, date)
            hours.extend(day.hours)
            day_warnings += [x for x in w if x not in day_warnings]
            date += dt.timedelta(days=1)
    election = el.Election(
        tuple(body.criteria), tuple(body.ascendant_signs), tuple(body.hour_rulers)
    )
    windows, found = el.search(
        start,
        end,
        body.step_minutes,
        located.point,
        settings,
        body.dignity_scheme(),
        election,
        voids,
        hours,
    )
    times = tuple(t for t in (start_time, end_time) if t is not None)
    warnings = warnings_out(times, (*extra, *found))
    warnings += [w for w in day_warnings if w not in warnings]
    return ElectionalResponse(
        settings=ElectionalSettings(
            **options_fields(settings),
            triplicities=body.triplicities,
            terms=body.terms,
            syzygy_degree=body.syzygy_degree,
            step_minutes=body.step_minutes,
            criteria=list(body.criteria),
            ascendant_signs=list(body.ascendant_signs),
            hour_rulers=list(body.hour_rulers),
            void_definition=body.void_definition,
        ),
        location=LocationInfo.of(located),
        start=Instant.of(start, zone),
        end=Instant.of(end, zone),
        windows=[
            WindowOut(
                start=Instant.of(w.start_jd, zone),
                end=Instant.of(w.end_jd, zone),
                minutes=round((w.end_jd - w.start_jd) * 1440.0, 1),
                clipped_start=w.clipped_start,
                clipped_end=w.clipped_end,
            )
            for w in windows
        ],
        warnings=warnings,
    )
