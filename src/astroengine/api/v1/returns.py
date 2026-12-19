"""Solar, lunar and planetary returns, and half returns (ADR-0037, ADR-0070)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo
from astroengine.api.v1.common import (
    Angles,
    AspectOptions,
    AspectOut,
    AspectSettingsOut,
    BodyOut,
    ChartOptions,
    DeclinationAspectOut,
    FixedStarOut,
    HousesOut,
    Instant,
    Located,
    Location,
    LocationInfo,
    LotOut,
    LunarPhaseOut,
    Natal,
    NatalExtraOptions,
    NatalExtraSettingsOut,
    NatalOut,
    OptionsOut,
    SectOut,
    Subject,
    TimeInfo,
    WarningOut,
    aspect_settings_fields,
    check_year,
    factors_fields,
    locate,
    natal,
    natal_extra_settings_fields,
    options_fields,
    time_info_at,
    warnings_out,
)
from astroengine.domain import returns as ret

router = APIRouter(tags=["returns"])


class ReturnsRequest(NatalExtraOptions, AspectOptions, ChartOptions):
    natal: Subject
    body: ret.ReturnBody = ret.ReturnBody.SUN
    after: dt.datetime = Field(
        description="The first return at or after this moment; naive = wall-clock time at "
        "`location`",
        examples=["2026-12-12T00:00:00"],
    )
    location: Location | None = Field(
        default=None, description="Where the return chart is cast; default the birth place"
    )
    half: bool = Field(
        default=False,
        description="Half return: the body opposite its natal place; sun and moon only (ADR-0070)",
    )

    @model_validator(mode="after")
    def _half_luminaries_only(self) -> Self:
        if self.half and not self.body.luminary:
            raise ValueError("half returns are for body 'sun' or 'moon' only")
        return self

    @field_validator("after")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    def settings(self, config: domain.AspectConfig) -> domain.ChartSettings:
        """Chart settings with the asteroids, stars and declination aspects (ADR-0063)."""
        return self.with_extras(self.chart_settings(config))


class ReturnSettings(NatalExtraSettingsOut, AspectSettingsOut, OptionsOut):
    body: ret.ReturnBody
    half: bool


def return_settings_fields(
    settings: domain.ChartSettings, config: domain.AspectConfig, body: ReturnsRequest
) -> dict[str, Any]:
    return {
        **options_fields(settings),
        **aspect_settings_fields(config),
        **natal_extra_settings_fields(settings),
        "body": body.body,
        "half": body.half,
    }


@dataclass(frozen=True, slots=True)
class ReturnCalc:
    """A return request resolved and calculated, shared by the calculation, drawing and
    interpretation routes so the three cast the same moment (ADR-0070)."""

    natal: Natal
    located: Located
    after: geo.ResolvedTime
    found: ret.FoundReturn
    chart: domain.Chart

    @property
    def jd_ut(self) -> float:
        return self.found.jd_ut

    def warnings(self) -> list[WarningOut]:
        return warnings_out(
            (self.natal.resolved, self.after), (*self.natal.chart.warnings, *self.chart.warnings)
        )


def calc_return(
    request: Request, body: ReturnsRequest, settings: domain.ChartSettings
) -> ReturnCalc:
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    after = geo.resolve_local_time(body.after, located.zone)
    found = ret.find_return(
        n.chart, body.body, engine.julian_day_ut(after.utc), located.point, half=body.half
    )
    chart = domain.calc_chart_jd(found.jd_ut, located.point, settings)
    return ReturnCalc(n, located, after, found, chart)


class ReturnPassOut(BaseModel):
    time: Instant
    retrograde: bool


class ReturnChartOut(BaseModel):
    time: TimeInfo = Field(description="The return moment, in the return place's time zone")
    location: LocationInfo
    bodies: list[BodyOut]
    angles: Angles
    houses: HousesOut
    sect: SectOut
    lots: list[LotOut]
    lunar_phase: LunarPhaseOut
    aspects: list[AspectOut]
    fixed_stars: list[FixedStarOut] = Field(description="As in /v1/chart (ADR-0063)")
    declination_aspects: list[DeclinationAspectOut] = Field(
        description="As in /v1/chart; empty unless requested (ADR-0063)"
    )
    passes: list[ReturnPassOut] = Field(
        description="Every pass of this return: one, or three when the planet turns retrograde "
        "over the point (ADR-0070); some may be before `after`"
    )
    pass_: int = Field(  # `pass` is a keyword: serialized under that name only
        serialization_alias="pass", description="1-based index of the pass cast"
    )


class ReturnsResponse(BaseModel):
    settings: ReturnSettings
    natal: NatalOut
    return_: ReturnChartOut = Field(alias="return", serialization_alias="return")
    warnings: list[WarningOut]


EXAMPLES: dict[str, Any] = {
    "solar": {
        "summary": "Next solar return at the birth place",
        "value": {
            "natal": {
                "datetime": "1991-02-27T08:00:00",
                "location": {"city": "Recife", "country": "BR"},
            },
            "after": "2026-12-12T00:00:00",
        },
    },
}


@router.post(
    "/returns",
    response_model=ReturnsResponse,
    response_model_by_alias=True,
    summary="Solar, lunar and planetary returns",
)
def returns(
    request: Request,
    response: Response,
    body: Annotated[ReturnsRequest, Body(openapi_examples=EXAMPLES)],
) -> ReturnsResponse:
    """Chart for the first moment, at or after `after`, when the body is back at its natal
    longitude (or, with `half`, opposite it), cast at the birth place or at `location`. A
    planet that turns retrograde over the point returns in three passes: the first at or after
    `after` is cast, and `passes` lists them all."""
    response.headers["Cache-Control"] = "no-store"
    config = body.aspect_config()
    settings = body.settings(config)
    c = calc_return(request, body, settings)
    chart = c.chart
    return ReturnsResponse(
        settings=ReturnSettings(**return_settings_fields(settings, config, body)),
        natal=c.natal.out(),
        **{
            "return": ReturnChartOut(
                time=time_info_at(c.jd_ut, c.located.zone),
                location=LocationInfo.of(c.located),
                bodies=[BodyOut.of(b) for b in chart.bodies],
                angles=Angles.of(chart.angles, chart.factors),
                houses=HousesOut.of(chart.houses),
                **factors_fields(chart.factors),
                aspects=[AspectOut.of(a) for a in chart.aspects],
                fixed_stars=[FixedStarOut.of(s) for s in chart.fixed_stars],
                declination_aspects=[DeclinationAspectOut.of(x) for x in chart.declination_aspects],
                passes=[
                    ReturnPassOut(time=Instant.of(p.jd_ut, c.located.zone), retrograde=p.retrograde)
                    for p in c.found.passes
                ],
                pass_=c.found.index + 1,
            )
        },
        warnings=c.warnings(),
    )
