"""Relocation and astrocartography (ADR-0086)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, interpretation
from astroengine.api.v1.common import (
    Angles,
    AspectOptions,
    AspectOut,
    AspectSettingsOut,
    BodyOut,
    ChartOptions,
    HousesOut,
    Location,
    LocationInfo,
    NatalOut,
    OptionsOut,
    Strict,
    Subject,
    TimeInfo,
    WarningOut,
    aspect_settings_fields,
    factors_fields,
    locate,
    options_fields,
    time_info_at,
    unique,
    warnings_out,
)
from astroengine.api.v1.interpretation import SectionOut
from astroengine.domain import astrocartography as acg

router = APIRouter(tags=["location"])


# --- relocation ------------------------------------------------------------------------------


class RelocationRequest(AspectOptions, ChartOptions, Subject):
    """The birth, resolved at the birth place (ADR-0008), and the place to relocate to."""

    relocated_to: Location


class RelocationSettings(AspectSettingsOut, OptionsOut):
    pass


class RelocationResponse(BaseModel):
    settings: RelocationSettings
    time: TimeInfo = Field(description="The birth time as resolved at the birth place")
    birth_location: LocationInfo
    chart: NatalOut = Field(description="The same instant at `relocated_to`")
    aspects: list[AspectOut]
    warnings: list[WarningOut]


RELOCATION_EXAMPLES: dict[str, Any] = {
    "move": {
        "summary": "Born in Recife, living in Lisbon",
        "value": {
            "datetime": "1991-02-27T08:00:00",
            "location": {"lat": -8.05, "lon": -34.9},
            "relocated_to": {"lat": 38.72, "lon": -9.14},
        },
    }
}


@router.post("/relocation", response_model=RelocationResponse, summary="Relocated chart")
def relocation(
    request: Request,
    response: Response,
    body: Annotated[RelocationRequest, Body(openapi_examples=RELOCATION_EXAMPLES)],
) -> RelocationResponse:
    """The birth instant cast at another place: new angles and houses, the same planets
    (ADR-0086)."""
    response.headers["Cache-Control"] = "no-store"
    settings = body.chart_settings(body.aspect_config())
    born = locate(request, body.location)
    resolved = body.resolve(born.zone)
    there = locate(request, body.relocated_to)
    c = domain.calc_chart(resolved.utc, there.point, settings)
    return RelocationResponse(
        settings=RelocationSettings(
            **options_fields(settings), **aspect_settings_fields(settings.aspects)
        ),
        time=TimeInfo.of(resolved, c.jd_ut),
        birth_location=LocationInfo.of(born),
        chart=NatalOut(
            time=time_info_at(c.jd_ut, there.zone),
            location=LocationInfo.of(there),
            bodies=[BodyOut.of(b) for b in c.bodies],
            angles=Angles.of(c.angles, c.factors),
            houses=HousesOut.of(c.houses),
            **factors_fields(c.factors),
            fixed_stars=[],
        ),
        aspects=[AspectOut.of(a) for a in c.aspects],
        warnings=warnings_out((resolved,), c.warnings),
    )


# --- astrocartography ------------------------------------------------------------------------


class MapRequest(Subject):
    bodies: list[domain.ChartPoint] = Field(
        default_factory=lambda: list(acg.DEFAULT_BODIES),
        description="Sun to Pluto by default; also north_node (true) and chiron",
    )
    max_latitude: float = Field(default=75.0, ge=10.0, le=85.0)
    latitude_step: float = Field(default=1.0, ge=0.25, le=5.0)
    near: Location | None = Field(default=None, description="Lists the lines near this place")
    max_distance_km: float = Field(default=500.0, gt=0.0, le=2000.0)

    @field_validator("bodies")
    @classmethod
    def _bodies(cls, value: list[domain.ChartPoint]) -> list[domain.ChartPoint]:
        unique(value, "bodies")
        if not value or any(p not in acg.BODIES for p in value):
            raise ValueError("bodies: the Sun to Pluto, north_node and chiron")
        return value


class MapSettings(Strict):
    bodies: list[domain.ChartPoint]
    max_latitude: float
    latitude_step: float
    max_distance_km: float


class LineOut(BaseModel):
    body: domain.ChartPoint
    angle: acg.LineAngle
    points: list[tuple[float, float]] = Field(
        description="[latitude, longitude] pairs by latitude; longitudes east-positive"
    )


class NearLineOut(BaseModel):
    body: domain.ChartPoint
    angle: acg.LineAngle
    distance_km: float


class MapResponse(BaseModel):
    settings: MapSettings
    time: TimeInfo
    birth_location: LocationInfo
    near: LocationInfo | None
    lines: list[LineOut]
    nearby: list[NearLineOut] = Field(description="Lines within max_distance_km of `near`")
    warnings: list[WarningOut]


@dataclass(frozen=True, slots=True)
class MapCalc:
    time: TimeInfo
    born: LocationInfo
    near: LocationInfo | None
    lines: tuple[acg.Line, ...]
    nearby: tuple[acg.NearLine, ...]
    warnings: list[WarningOut]


def run(request: Request, body: MapRequest) -> MapCalc:
    born = locate(request, body.location)
    resolved = body.resolve(born.zone)
    jd = engine.julian_day_ut(resolved.utc)
    lines, found = acg.calc_lines(jd, body.bodies, body.max_latitude, body.latitude_step)
    near = None if body.near is None else locate(request, body.near)
    close: tuple[acg.NearLine, ...] = ()
    if near is not None:
        close = acg.nearby(jd, body.bodies, near.point, body.max_latitude, body.max_distance_km)
    return MapCalc(
        TimeInfo.of(resolved, jd),
        LocationInfo.of(born),
        None if near is None else LocationInfo.of(near),
        lines,
        close,
        warnings_out((resolved,), found),
    )


def _settings(body: MapRequest) -> MapSettings:
    return MapSettings(
        bodies=list(body.bodies),
        max_latitude=body.max_latitude,
        latitude_step=body.latitude_step,
        max_distance_km=body.max_distance_km,
    )


MAP_EXAMPLES: dict[str, Any] = {
    "near": {
        "summary": "Lines of a Recife birth, and those within 500 km of Lisbon",
        "value": {
            "datetime": "1991-02-27T08:00:00",
            "location": {"lat": -8.05, "lon": -34.9},
            "near": {"lat": 38.72, "lon": -9.14},
        },
    }
}


@router.post("/astrocartography", response_model=MapResponse, summary="Astrocartography lines")
def astrocartography(
    request: Request,
    response: Response,
    body: Annotated[MapRequest, Body(openapi_examples=MAP_EXAMPLES)],
) -> MapResponse:
    """Where each body was rising (asc), setting (dsc), culminating (mc) or anti-culminating
    (ic) at the birth instant, as lines of [latitude, longitude]; with `near`, the lines close
    to a place (ADR-0086)."""
    response.headers["Cache-Control"] = "no-store"
    c = run(request, body)
    return MapResponse(
        settings=_settings(body),
        time=c.time,
        birth_location=c.born,
        near=c.near,
        lines=[
            LineOut(
                body=x.point,
                angle=x.angle,
                points=[(round(a, 4), round(b, 4)) for a, b in x.points],
            )
            for x in c.lines
        ],
        nearby=[
            NearLineOut(body=x.point, angle=x.angle, distance_km=round(x.distance_km, 1))
            for x in c.nearby
        ],
        warnings=c.warnings,
    )


class MapInterpretationRequest(MapRequest):
    language: interpretation.Language = Field(
        default=interpretation.Language.PT_BR, description="Language of the texts"
    )

    @model_validator(mode="after")
    def _needs_near(self) -> Self:
        if self.near is None:
            raise ValueError("near is required: the texts are for the lines near a place")
        return self


class MapInterpretationResponse(BaseModel):
    settings: MapSettings
    near: LocationInfo
    sections: list[SectionOut]
    warnings: list[WarningOut]


@router.post(
    "/interpretation/astrocartography",
    response_model=MapInterpretationResponse,
    response_model_exclude_none=True,
    summary="Texts for the lines near a place",
    tags=["interpretation"],
)
def interpret_astrocartography(
    request: Request,
    response: Response,
    body: Annotated[MapInterpretationRequest, Body(openapi_examples=MAP_EXAMPLES)],
) -> MapInterpretationResponse:
    """A section per line near `near` (required here), nearest first (ADR-0086)."""
    response.headers["Cache-Control"] = "no-store"
    c = run(request, body)
    assert c.near is not None
    sections = interpretation.interpret_astrocartography(
        c.nearby, interpretation.catalog(body.language)
    )
    return MapInterpretationResponse(
        settings=_settings(body),
        near=c.near,
        sections=[SectionOut.of(s) for s in sections],
        warnings=c.warnings,
    )
