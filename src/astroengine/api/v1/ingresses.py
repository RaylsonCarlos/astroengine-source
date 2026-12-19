"""Ingress charts (ADR-0085)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo, interpretation
from astroengine.api.v1.common import (
    Angles,
    AspectOptions,
    AspectOut,
    AspectSettingsOut,
    BodyOut,
    ChartOptions,
    HousesOut,
    Instant,
    Located,
    Location,
    LocationInfo,
    NatalOut,
    OptionsOut,
    WarningOut,
    aspect_settings_fields,
    check_year,
    factors_fields,
    locate,
    options_fields,
    time_info_at,
    unique,
    utc_moment,
    warnings_out,
)
from astroengine.api.v1.interpretation import SectionOut
from astroengine.domain import ingresses as ing
from astroengine.domain.horary import ruler

router = APIRouter(tags=["mundane"])


class IngressRequest(AspectOptions, ChartOptions):
    body: domain.ChartPoint = Field(
        default=domain.ChartPoint.SUN, description="sun (default), moon, mercury to pluto"
    )
    signs: list[domain.Sign] = Field(
        default_factory=lambda: list(ing.CARDINAL),
        description="Signs whose ingresses are wanted; default the four cardinal signs",
    )
    start: dt.datetime = Field(description="Naive is UTC", examples=["2027-01-01T00:00:00Z"])
    end: dt.datetime = Field(description=f"At most {ing.MAX_DAYS:.0f} days after start")
    location: Location | None = Field(
        default=None,
        description=f"Casts a chart per ingress at this place (at most {ing.MAX_CHARTS})",
    )
    timezone: str | None = Field(
        default=None, description="IANA zone for local times when there is no location"
    )

    @field_validator("start", "end")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @field_validator("signs")
    @classmethod
    def _signs(cls, value: list[domain.Sign]) -> list[domain.Sign]:
        unique(value, "signs")
        if not value:
            raise ValueError("give at least one sign")
        return value

    @field_validator("body")
    @classmethod
    def _body(cls, value: domain.ChartPoint) -> domain.ChartPoint:
        if value not in ing.BODIES:
            raise ValueError("body must be the Sun, the Moon or a planet from Mercury to Pluto")
        return value

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                geo.zone(value)
            except geo.UnknownTimezoneError:
                raise ValueError(f"unknown time zone: {value}") from None
        return value

    @model_validator(mode="after")
    def _order(self) -> Self:
        if utc_moment(self.end) < utc_moment(self.start):
            raise ValueError("end must not be before start")
        return self


class IngressSettings(AspectSettingsOut, OptionsOut):
    body: domain.ChartPoint
    signs: list[domain.Sign]
    timezone: str | None


class IngressChartOut(NatalOut):
    aspects: list[AspectOut]
    ascendant_sign: domain.Sign
    lord_of_the_year: domain.ChartPoint = Field(
        description="Traditional ruler of the Ascendant: the lord of the year or season"
    )


class IngressOut(BaseModel):
    body: domain.ChartPoint
    sign: domain.Sign = Field(description="The sign entered")
    time: Instant
    retrograde: bool = Field(description="Entered moving backward")
    chart: IngressChartOut | None = Field(description="The chart at `location`; null without")


class IngressResponse(BaseModel):
    settings: IngressSettings
    location: LocationInfo | None
    ingresses: list[IngressOut]
    warnings: list[WarningOut]


@dataclass(frozen=True, slots=True)
class IngressCalc:
    found: tuple[ing.Ingress, ...]
    charts: tuple[domain.Chart | None, ...]
    located: Located | None
    zone: str | None
    warnings: list[WarningOut]


def run(request: Request, body: IngressRequest) -> IngressCalc:
    start = engine.julian_day_ut(utc_moment(body.start))
    end = engine.julian_day_ut(utc_moment(body.end))
    settings = body.chart_settings(body.aspect_config())
    options = engine.CalcOptions(zodiac=settings.zodiac, ayanamsa=settings.ayanamsa)
    located = None if body.location is None else locate(request, body.location)
    ing.check_range(start, end)
    found, warnings = ing.find_ingresses(body.body, start, end, body.signs, options)
    charts: tuple[domain.Chart | None, ...] = (None,) * len(found)
    chart_warnings: tuple[domain.ChartWarning, ...] = ()
    if located is not None:
        if len(found) > ing.MAX_CHARTS:
            raise domain.RangeTooLargeError(
                f"{len(found)} ingresses; at most {ing.MAX_CHARTS} charts per request"
            )
        charts = tuple(domain.calc_chart_jd(x.jd_ut, located.point, settings) for x in found)
        chart_warnings = tuple(w for c in charts if c is not None for w in c.warnings)
    zone = located.zone if located is not None else body.timezone
    return IngressCalc(found, charts, located, zone, warnings_out((), (*warnings, *chart_warnings)))


def _chart_out(c: domain.Chart, located: Located) -> IngressChartOut:
    asc = next(a for a in c.angles if a.point is domain.ChartPoint.ASCENDANT).position.sign
    return IngressChartOut(
        time=time_info_at(c.jd_ut, located.zone),
        location=LocationInfo.of(located),
        bodies=[BodyOut.of(b) for b in c.bodies],
        angles=Angles.of(c.angles, c.factors),
        houses=HousesOut.of(c.houses),
        **factors_fields(c.factors),
        fixed_stars=[],
        aspects=[AspectOut.of(a) for a in c.aspects],
        ascendant_sign=asc,
        lord_of_the_year=ruler(asc, domain.Rulership.TRADITIONAL),
    )


def _settings(body: IngressRequest) -> IngressSettings:
    settings = body.chart_settings(body.aspect_config())
    return IngressSettings(
        **options_fields(settings),
        **aspect_settings_fields(settings.aspects),
        body=body.body,
        signs=list(body.signs),
        timezone=body.timezone,
    )


EXAMPLES: dict[str, Any] = {
    "year": {
        "summary": "The Sun's cardinal ingresses of 2027 at Brasília",
        "value": {
            "start": "2027-01-01T00:00:00Z",
            "end": "2027-12-31T23:59:59Z",
            "location": {"lat": -15.79, "lon": -47.88},
        },
    },
    "jupiter": {
        "summary": "Jupiter's sign ingresses over a decade",
        "value": {
            "body": "jupiter",
            "signs": [s.value for s in domain.Sign],
            "start": "2027-01-01T00:00:00Z",
            "end": "2036-12-31T00:00:00Z",
        },
    },
}


@router.post("/ingresses", response_model=IngressResponse, summary="Ingresses and their charts")
def ingresses(
    request: Request,
    response: Response,
    body: Annotated[IngressRequest, Body(openapi_examples=EXAMPLES)],
) -> IngressResponse:
    """Every entry of a body into the chosen signs over a range (at most 3660 days), retrograde
    re-entries included; with `location`, the chart of each ingress at that place, its
    Ascendant and the lord of the year (ADR-0085)."""
    response.headers["Cache-Control"] = "no-store"
    c = run(request, body)
    return IngressResponse(
        settings=_settings(body),
        location=None if c.located is None else LocationInfo.of(c.located),
        ingresses=[
            IngressOut(
                body=x.body,
                sign=x.sign,
                time=Instant.of(x.jd_ut, c.zone),
                retrograde=x.retrograde,
                chart=None if ch is None or c.located is None else _chart_out(ch, c.located),
            )
            for x, ch in zip(c.found, c.charts, strict=True)
        ],
        warnings=c.warnings,
    )


class IngressInterpretationRequest(IngressRequest):
    language: interpretation.Language = Field(
        default=interpretation.Language.PT_BR, description="Language of the texts"
    )


class IngressInterpretationResponse(BaseModel):
    settings: IngressSettings
    sections: list[SectionOut]
    warnings: list[WarningOut]


@router.post(
    "/interpretation/ingresses",
    response_model=IngressInterpretationResponse,
    response_model_exclude_none=True,
    summary="Texts for the Sun's ingress charts",
    tags=["interpretation"],
)
def interpret_ingresses(
    request: Request,
    response: Response,
    body: Annotated[IngressInterpretationRequest, Body(openapi_examples=EXAMPLES)],
) -> IngressInterpretationResponse:
    """A section per Sun ingress with a chart (a `location` is needed): the Ascendant of the
    ingress chart, with the lord of the year (ADR-0085)."""
    response.headers["Cache-Control"] = "no-store"
    c = run(request, body)
    pairs = [
        (x, ch)
        for x, ch in zip(c.found, c.charts, strict=True)
        if ch is not None and x.body is domain.ChartPoint.SUN
    ]
    sections = interpretation.interpret_ingresses(pairs, interpretation.catalog(body.language))
    return IngressInterpretationResponse(
        settings=_settings(body),
        sections=[SectionOut.of(s, c.zone) for s in sections],
        warnings=c.warnings,
    )
