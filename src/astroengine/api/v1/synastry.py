"""Synastry, midpoint composite and Davison charts (ADR-0034, ADR-0038)."""

from __future__ import annotations

from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, model_validator

from astroengine import domain
from astroengine.api.v1.common import (
    Angles,
    AspectOptions,
    AspectOut,
    AspectSettingsOut,
    BodyOut,
    ChartOptions,
    HousesOut,
    LocationInfo,
    NatalOut,
    OptionsOut,
    StaticAspectOut,
    Subject,
    TimeInfo,
    WarningOut,
    ZodiacPoint,
    aspect_settings_fields,
    located_at,
    natal,
    options_fields,
    time_info_at,
    warnings_out,
)
from astroengine.domain import synastry as syn

router = APIRouter(tags=["synastry"])

_PAIR = {
    "first": {"datetime": "1991-02-27T08:00:00", "location": {"city": "Recife", "country": "BR"}},
    "second": {"datetime": "1988-07-01T17:00:00", "location": {"lat": -23.5505, "lon": -46.6333}},
}


class SynastryRequest(AspectOptions, ChartOptions):
    first: Subject
    second: Subject


class PairSettings(AspectSettingsOut, OptionsOut):
    pass


class OverlayOut(BaseModel):
    point: domain.ChartPoint
    house: int = Field(description="House of the other chart the point falls in")


class Overlays(BaseModel):
    first_in_second: list[OverlayOut]
    second_in_first: list[OverlayOut]


class SynastryResponse(BaseModel):
    settings: PairSettings
    first: NatalOut
    second: NatalOut
    aspects: list[StaticAspectOut] = Field(description="first = point of the first chart")
    overlays: Overlays
    warnings: list[WarningOut]


@router.post(
    "/synastry",
    response_model=SynastryResponse,
    summary="Synastry",
)
def synastry(
    request: Request,
    response: Response,
    body: Annotated[
        SynastryRequest, Body(openapi_examples={"pair": {"summary": "Two births", "value": _PAIR}})
    ],
) -> SynastryResponse:
    """Aspects between two charts and where each chart's points fall in the other's houses."""
    response.headers["Cache-Control"] = "no-store"
    config = body.aspect_config()
    settings = body.chart_settings(config)
    a, b = natal(request, body.first, settings), natal(request, body.second, settings)
    result = syn.calc_synastry(a.chart, b.chart, config)
    return SynastryResponse(
        settings=PairSettings(**options_fields(settings), **aspect_settings_fields(config)),
        first=a.out(),
        second=b.out(),
        aspects=[StaticAspectOut.of(x) for x in result.aspects],
        overlays=Overlays(
            first_in_second=[
                OverlayOut(point=o.point, house=o.house) for o in result.first_in_second
            ],
            second_in_first=[
                OverlayOut(point=o.point, house=o.house) for o in result.second_in_first
            ],
        ),
        warnings=warnings_out((a.resolved, b.resolved), (*a.chart.warnings, *b.chart.warnings)),
    )


# --- composite -----------------------------------------------------------------------------


class CompositeRequest(AspectOptions, ChartOptions):
    first: Subject
    second: Subject
    method: syn.CompositeMethod = syn.CompositeMethod.MIDPOINT
    composite_houses: syn.CompositeHouses | None = Field(
        default=None, description="midpoint method only; default derived"
    )
    davison_location: syn.DavisonLocation | None = Field(
        default=None, description="davison method only; default great_circle"
    )

    @model_validator(mode="after")
    def _method_options(self) -> Self:
        if self.method is syn.CompositeMethod.MIDPOINT and self.davison_location is not None:
            raise ValueError("davison_location applies to method 'davison' only")
        if self.method is syn.CompositeMethod.DAVISON and self.composite_houses is not None:
            raise ValueError("composite_houses applies to method 'midpoint' only")
        return self


class CompositeSettings(AspectSettingsOut, OptionsOut):
    method: syn.CompositeMethod
    composite_houses: syn.CompositeHouses | None
    davison_location: syn.DavisonLocation | None


class SubjectInfo(BaseModel):
    time: TimeInfo
    location: LocationInfo


class CompositeBodyOut(BaseModel):
    name: domain.ChartPoint
    longitude: float
    sign: domain.Sign
    degree_in_sign: float
    house: int


class MidpointCompositeOut(BaseModel):
    method: Literal["midpoint"] = "midpoint"
    bodies: list[CompositeBodyOut]
    angles: Angles
    houses: HousesOut
    aspects: list[StaticAspectOut]


class DavisonOut(BaseModel):
    method: Literal["davison"] = "davison"
    time: TimeInfo
    location: LocationInfo
    bodies: list[BodyOut]
    angles: Angles
    houses: HousesOut
    aspects: list[AspectOut]


class CompositeResponse(BaseModel):
    settings: CompositeSettings
    first: SubjectInfo
    second: SubjectInfo
    composite: MidpointCompositeOut | DavisonOut = Field(discriminator="method")
    warnings: list[WarningOut]


COMPOSITE_EXAMPLES: dict[str, Any] = {
    "midpoint": {"summary": "Midpoint composite", "value": _PAIR},
    "davison": {"summary": "Davison chart", "value": {**_PAIR, "method": "davison"}},
}


@router.post("/composite", response_model=CompositeResponse, summary="Composite chart")
def composite(
    request: Request,
    response: Response,
    body: Annotated[CompositeRequest, Body(openapi_examples=COMPOSITE_EXAMPLES)],
) -> CompositeResponse:
    """Midpoint composite (default) or Davison chart of two births."""
    response.headers["Cache-Control"] = "no-store"
    config = body.aspect_config()
    settings = body.chart_settings(config)
    a, b = natal(request, body.first, settings), natal(request, body.second, settings)
    houses_method = davison_location = None
    out: MidpointCompositeOut | DavisonOut
    if body.method is syn.CompositeMethod.MIDPOINT:
        houses_method = body.composite_houses or syn.CompositeHouses.DERIVED
        c = syn.calc_composite(
            a.chart, a.located.point, b.chart, b.located.point, houses_method, settings
        )
        out = MidpointCompositeOut(
            bodies=[
                CompositeBodyOut(
                    name=x.point, **ZodiacPoint.of(x.position).model_dump(), house=x.house
                )
                for x in c.bodies
            ],
            angles=Angles.of(c.angles),
            houses=HousesOut.of(c.houses),
            aspects=[StaticAspectOut.of(x) for x in c.aspects],
        )
        extra = c.warnings
    else:
        davison_location = body.davison_location or syn.DavisonLocation.GREAT_CIRCLE
        jd, point, chart = syn.calc_davison(
            a.chart, a.located.point, b.chart, b.located.point, davison_location, settings
        )
        place = located_at(point)
        out = DavisonOut(
            time=time_info_at(jd, place.zone),
            location=LocationInfo.of(place),
            bodies=[BodyOut.of(x) for x in chart.bodies],
            angles=Angles.of(chart.angles),
            houses=HousesOut.of(chart.houses),
            aspects=[AspectOut.of(x) for x in chart.aspects],
        )
        extra = chart.warnings
    return CompositeResponse(
        settings=CompositeSettings(
            **options_fields(settings),
            **aspect_settings_fields(config),
            method=body.method,
            composite_houses=houses_method,
            davison_location=davison_location,
        ),
        first=SubjectInfo(time=a.out().time, location=a.out().location),
        second=SubjectInfo(time=b.out().time, location=b.out().location),
        composite=out,
        warnings=warnings_out(
            (a.resolved, b.resolved), (*a.chart.warnings, *b.chart.warnings, *extra)
        ),
    )
