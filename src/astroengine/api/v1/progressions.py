"""Progressions and solar arc directions (ADR-0034, ADR-0036)."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo
from astroengine.api.v1.common import (
    Angles,
    AspectSettingsOut,
    BodyInNatalOut,
    ChartOptions,
    FixedStarOut,
    HousesOut,
    Location,
    LotOut,
    LunarPhaseOut,
    NatalExtraOptions,
    NatalExtraSettingsOut,
    NatalOut,
    OptionsOut,
    SectOut,
    Subject,
    TightAspectOptions,
    WarningOut,
    aspect_settings_fields,
    check_year,
    factors_fields,
    locate,
    natal,
    natal_extra_settings_fields,
    options_fields,
    warnings_out,
)
from astroengine.domain import AspectType
from astroengine.domain import progressions as prog

router = APIRouter(tags=["progressions"])


class ProgressionsRequest(NatalExtraOptions, TightAspectOptions, ChartOptions):
    natal: Subject
    date: dt.datetime = Field(
        description="The moment in life to progress to; naive = wall-clock time at `location`",
        examples=["2026-12-12T12:00:00"],
    )
    location: Location | None = Field(
        default=None, description="Time zone of a naive date; default the birth place"
    )
    method: prog.ProgressionMethod = prog.ProgressionMethod.SECONDARY
    progressed_angles: prog.ProgressedAngles | None = Field(
        default=None, description="Not for solar_arc; default solar_arc (MC by the solar arc)"
    )

    @field_validator("date")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @model_validator(mode="after")
    def _angles_need_progression(self) -> Self:
        if self.method is prog.ProgressionMethod.SOLAR_ARC and self.progressed_angles is not None:
            raise ValueError("progressed_angles does not apply to method 'solar_arc'")
        return self

    def settings(self) -> domain.ChartSettings:
        """Chart settings with the asteroids, stars and declination aspects (ADR-0063)."""
        return self.with_extras(self.chart_settings())


class ProgressionSettings(NatalExtraSettingsOut, AspectSettingsOut, OptionsOut):
    method: prog.ProgressionMethod
    progressed_angles: prog.ProgressedAngles | None


def progression_settings_fields(
    settings: domain.ChartSettings, config: domain.AspectConfig, p: prog.Progression
) -> dict[str, Any]:
    return {
        **options_fields(settings),
        **aspect_settings_fields(config),
        **natal_extra_settings_fields(settings),
        "method": p.method,
        "progressed_angles": p.angles_method,
    }


class ProgressedAspectOut(BaseModel):
    progressed: domain.ChartPoint
    natal: domain.ChartPoint
    type: AspectType
    aspect_class: domain.AspectClass
    angle: float
    separation: float
    orb: float
    motion: domain.AspectMotion


class ProgressedBodyOut(BodyInNatalOut):
    dignities: list[domain.Dignity] = Field(description="Essential dignities (ADR-0051)")
    declination: float | None = Field(
        description="Progressed declination (ADR-0063); null for solar arc"
    )
    out_of_bounds: bool | None = Field(
        description="Declination beyond the obliquity (ADR-0059); null for solar arc"
    )


class ProgressedOut(BaseModel):
    julian_day_ut: float | None = Field(description="Progressed moment; null for solar arc")
    years: float = Field(description="Years of life (tropical years) at the date")
    arc: float = Field(description="Solar arc in degrees")
    bodies: list[ProgressedBodyOut]
    angles: Angles
    houses: HousesOut
    sect: SectOut
    lots: list[LotOut] = Field(description="Houses are natal houses, as for the bodies")
    lunar_phase: LunarPhaseOut
    star_contacts: list[FixedStarOut] = Field(
        description="Stars, at their natal positions, conjunct a progressed point; empty unless "
        "requested (ADR-0063)"
    )


class ProgressedDeclinationAspectOut(BaseModel):
    progressed: domain.ChartPoint
    natal: domain.ChartPoint
    type: domain.DeclinationType
    orb: float = Field(description="|d1 - d2| for a parallel, |d1 + d2| for a contraparallel")


class ProgressionsResponse(BaseModel):
    settings: ProgressionSettings
    natal: NatalOut
    progressed: ProgressedOut
    aspects: list[ProgressedAspectOut]
    declination_aspects: list[ProgressedDeclinationAspectOut] = Field(
        description="Progressed body to natal body; empty unless requested, and for solar arc "
        "(ADR-0063)"
    )
    warnings: list[WarningOut]


EXAMPLES: dict[str, Any] = {
    "secondary": {
        "summary": "Secondary progressions",
        "value": {
            "natal": {
                "datetime": "1991-02-27T08:00:00",
                "location": {"city": "Recife", "country": "BR"},
            },
            "date": "2026-12-12T12:00:00",
        },
    },
}


@router.post("/progressions", response_model=ProgressionsResponse, summary="Progressions")
def progressions(
    request: Request,
    response: Response,
    body: Annotated[ProgressionsRequest, Body(openapi_examples=EXAMPLES)],
) -> ProgressionsResponse:
    """Progressed (or solar-arc directed) chart for a date and its aspects to the natal chart."""
    response.headers["Cache-Control"] = "no-store"
    config = body.aspect_config()
    settings = body.settings()
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    resolved = geo.resolve_local_time(body.date, located.zone)
    angles = body.progressed_angles or prog.ProgressedAngles.SOLAR_ARC
    p = prog.calc_progressions(
        n.chart,
        n.located.point,
        engine.julian_day_ut(resolved.utc),
        body.method,
        angles,
        config,
    )
    return ProgressionsResponse(
        settings=ProgressionSettings(**progression_settings_fields(settings, config, p)),
        natal=n.out(),
        progressed=ProgressedOut(
            julian_day_ut=p.progressed_jd,
            years=p.years,
            arc=p.arc,
            bodies=[
                ProgressedBodyOut(
                    name=b.point,
                    longitude=b.position.longitude,
                    sign=b.position.sign,
                    degree_in_sign=b.position.degree_in_sign,
                    latitude=b.latitude,
                    distance_au=b.distance_au,
                    speed_longitude=b.speed_longitude,
                    retrograde=b.retrograde,
                    natal_house=b.house,
                    dignities=list(b.dignities),
                    declination=b.declination,
                    out_of_bounds=None if b.declination is None else b.out_of_bounds,
                )
                for b in p.bodies
            ],
            angles=Angles.of(p.angles, p.factors),
            houses=HousesOut.of(p.houses),
            **factors_fields(p.factors),
            star_contacts=[FixedStarOut.of(s) for s in p.star_contacts],
        ),
        aspects=[
            ProgressedAspectOut(
                progressed=domain.ChartPoint(a.first),
                natal=domain.ChartPoint(a.second),
                type=a.type,
                aspect_class=a.type.aspect_class,
                angle=a.type.angle,
                separation=a.separation,
                orb=a.orb,
                motion=a.motion,
            )
            for a in p.aspects
        ],
        declination_aspects=[
            ProgressedDeclinationAspectOut(
                progressed=domain.ChartPoint(a.first),
                natal=domain.ChartPoint(a.second),
                type=a.type,
                orb=a.orb,
            )
            for a in p.declination_aspects
        ],
        warnings=warnings_out((n.resolved, resolved), (*n.chart.warnings, *p.warnings)),
    )
