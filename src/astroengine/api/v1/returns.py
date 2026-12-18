"""Solar and lunar returns (ADR-0037)."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator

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
    Location,
    LocationInfo,
    LotOut,
    LunarPhaseOut,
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

    @field_validator("after")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    def settings(self, config: domain.AspectConfig) -> domain.ChartSettings:
        """Chart settings with the asteroids, stars and declination aspects (ADR-0063)."""
        return self.with_extras(self.chart_settings(config))


class ReturnSettings(NatalExtraSettingsOut, AspectSettingsOut, OptionsOut):
    body: ret.ReturnBody


def return_settings_fields(
    settings: domain.ChartSettings, config: domain.AspectConfig, body: ret.ReturnBody
) -> dict[str, Any]:
    return {
        **options_fields(settings),
        **aspect_settings_fields(config),
        **natal_extra_settings_fields(settings),
        "body": body,
    }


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
    summary="Solar and lunar returns",
)
def returns(
    request: Request,
    response: Response,
    body: Annotated[ReturnsRequest, Body(openapi_examples=EXAMPLES)],
) -> ReturnsResponse:
    """Chart for the first moment, at or after `after`, when the Sun (or the Moon) is back at its
    natal longitude, cast at the birth place or at `location`."""
    response.headers["Cache-Control"] = "no-store"
    config = body.aspect_config()
    settings = body.settings(config)
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    after = geo.resolve_local_time(body.after, located.zone)
    jd = ret.find_return(n.chart, body.body, engine.julian_day_ut(after.utc), located.point)
    chart = domain.calc_chart_jd(jd, located.point, settings)
    return ReturnsResponse(
        settings=ReturnSettings(**return_settings_fields(settings, config, body.body)),
        natal=n.out(),
        **{
            "return": ReturnChartOut(
                time=time_info_at(jd, located.zone),
                location=LocationInfo.of(located),
                bodies=[BodyOut.of(b) for b in chart.bodies],
                angles=Angles.of(chart.angles, chart.factors),
                houses=HousesOut.of(chart.houses),
                **factors_fields(chart.factors),
                aspects=[AspectOut.of(a) for a in chart.aspects],
                fixed_stars=[FixedStarOut.of(s) for s in chart.fixed_stars],
                declination_aspects=[DeclinationAspectOut.of(x) for x in chart.declination_aspects],
            )
        },
        warnings=warnings_out((n.resolved, after), (*n.chart.warnings, *chart.warnings)),
    )
