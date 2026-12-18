"""Midpoint trees and harmonic charts (ADR-0064)."""

from __future__ import annotations

from dataclasses import replace
from enum import StrEnum
from typing import Annotated, Any, ClassVar, Literal

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator

from astroengine import domain
from astroengine.api.v1.common import (
    MAX_ORB,
    AspectOptions,
    AspectSettingsOut,
    ChartOptions,
    LocationInfo,
    OptionsOut,
    StaticAspectOut,
    Subject,
    TimeInfo,
    WarningOut,
    ZodiacPoint,
    aspect_settings_fields,
    natal,
    options_fields,
    unique,
    warnings_out,
)
from astroengine.domain import AspectType, ChartPoint
from astroengine.domain import midpoints as mid

router = APIRouter(tags=["midpoints"])

_BIRTH = {"datetime": "1991-02-27T08:00:00", "location": {"city": "Recife", "country": "BR"}}
_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"description": "Invalid request, ambiguous or unknown location, bad date"}
}


class MidpointPoint(StrEnum):
    """Points a midpoint request can use (ADR-0064)."""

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
    NORTH_NODE = "north_node"
    CHIRON = "chiron"
    LILITH = "lilith"
    CERES = "ceres"
    PALLAS = "pallas"
    JUNO = "juno"
    VESTA = "vesta"
    ASCENDANT = "ascendant"
    MC = "mc"


def _longitudes(chart: domain.Chart) -> dict[ChartPoint, float]:
    lons = {b.point: b.position.longitude for b in chart.bodies}
    return lons | {a.point: a.position.longitude for a in chart.angles}


# --- midpoints -----------------------------------------------------------------------------


class MidpointsRequest(ChartOptions, Subject):
    points: list[MidpointPoint] | None = Field(
        default=None,
        description="Points to combine; default Sun to Pluto, the node, Ascendant and MC",
    )
    dial: Literal[360, 90, 45] = Field(
        default=90, description="Dial in degrees: 90 (default), 45 or 360"
    )
    orb: float = Field(
        default=mid.DEFAULT_MIDPOINT_ORB,
        ge=mid.MIN_MIDPOINT_ORB,
        le=mid.MAX_MIDPOINT_ORB,
        description="Orb of the tree contacts on the dial, in degrees",
    )

    @field_validator("points")
    @classmethod
    def _no_repeats(cls, value: list[MidpointPoint] | None) -> list[MidpointPoint] | None:
        if value is not None and len(value) < 3:
            raise ValueError("give at least three points")
        return unique(value, "points")

    def chosen(self) -> tuple[ChartPoint, ...]:
        if self.points is None:
            return mid.DEFAULT_MIDPOINT_POINTS
        return tuple(ChartPoint(p.value) for p in self.points)


class MidpointSettings(OptionsOut):
    points: list[ChartPoint]
    dial: int
    orb: float


class MidpointOut(BaseModel):
    first: ChartPoint
    second: ChartPoint
    longitude: float = Field(description="The nearer midpoint, degrees [0, 360)")
    sign: domain.Sign
    degree_in_sign: float
    dial_position: float = Field(description="Longitude modulo the dial, [0, dial)")


class ContactOut(BaseModel):
    first: ChartPoint
    second: ChartPoint
    angle: float = Field(description="Aspect from the focus to the nearer midpoint: 0 to 180")
    orb: float


class TreeOut(BaseModel):
    focus: ChartPoint
    contacts: list[ContactOut] = Field(description="Pairs whose midpoint touches the focus")


class MidpointsResponse(BaseModel):
    settings: MidpointSettings
    time: TimeInfo
    location: LocationInfo
    midpoints: list[MidpointOut]
    trees: list[TreeOut]
    warnings: list[WarningOut]


MIDPOINT_EXAMPLES: dict[str, Any] = {
    "dial90": {"summary": "Midpoint trees on the 90° dial", "value": _BIRTH},
    "dial45": {
        "summary": "45° dial, tighter orb, with Chiron",
        "value": {
            **_BIRTH,
            "dial": 45,
            "orb": 1,
            "points": [
                "sun",
                "moon",
                "mercury",
                "venus",
                "mars",
                "jupiter",
                "saturn",
                "uranus",
                "neptune",
                "pluto",
                "north_node",
                "chiron",
                "ascendant",
                "mc",
            ],
        },
    },
}


@router.post(
    "/midpoints",
    response_model=MidpointsResponse,
    summary="Midpoints and midpoint trees",
    responses=_ERRORS,
)
def midpoints(
    request: Request,
    response: Response,
    body: Annotated[MidpointsRequest, Body(openapi_examples=MIDPOINT_EXAMPLES)],
) -> MidpointsResponse:
    """Every pair's nearer midpoint and, for each point, the pairs whose midpoint falls on it on
    the dial (a midpoint tree; ADR-0064)."""
    response.headers["Cache-Control"] = "no-store"  # birth data (ADR-0022)
    chosen = body.chosen()
    asteroids = tuple(a for a in domain.ASTEROIDS if a in chosen)
    settings = replace(body.chart_settings(), asteroids=asteroids)
    n = natal(request, body, settings)
    lons = _longitudes(n.chart)
    # A body the chart could not compute (Chiron, an asteroid) is left out, with its warning.
    found, trees = mid.calc_midpoints(
        [(p, lons[p]) for p in chosen if p in lons], mid.Dial(body.dial), body.orb
    )
    return MidpointsResponse(
        settings=MidpointSettings(
            **options_fields(settings), points=list(chosen), dial=body.dial, orb=body.orb
        ),
        time=TimeInfo.of(n.resolved, n.chart.jd_ut),
        location=LocationInfo.of(n.located),
        midpoints=[
            MidpointOut(
                first=m.first,
                second=m.second,
                **ZodiacPoint.of(m.position).model_dump(),
                dial_position=m.dial_position,
            )
            for m in found
        ],
        trees=[
            TreeOut(
                focus=t.focus,
                contacts=[
                    ContactOut(first=c.first, second=c.second, angle=c.angle, orb=c.orb)
                    for c in t.contacts
                ],
            )
            for t in trees
        ],
        warnings=warnings_out((n.resolved,), n.chart.warnings),
    )


# --- harmonics -----------------------------------------------------------------------------


class HarmonicAspectOptions(AspectOptions):
    """Conjunction and opposition, 2° each, between harmonic positions (ADR-0064)."""

    DEFAULT_ASPECTS: ClassVar[tuple[AspectType, ...]] = (
        AspectType.CONJUNCTION,
        AspectType.OPPOSITION,
    )
    DEFAULT_ORB: ClassVar[float | None] = mid.HARMONIC_ORB

    aspects: list[AspectType] | None = Field(
        default=None, description="Aspects in the harmonic chart; default conjunction, opposition"
    )
    orbs: dict[AspectType, Annotated[float, Field(ge=0, le=MAX_ORB)]] = Field(
        default_factory=dict, description="Per-aspect orbs in the harmonic chart; default 2"
    )


class HarmonicsRequest(HarmonicAspectOptions, ChartOptions, Subject):
    harmonic: int = Field(
        ge=mid.MIN_HARMONIC,
        le=mid.MAX_HARMONIC,
        description="The harmonic number N: every longitude is multiplied by N",
        examples=[5],
    )


class HarmonicSettings(AspectSettingsOut, OptionsOut):
    harmonic: int


class HarmonicPointOut(BaseModel):
    name: ChartPoint
    longitude: float = Field(description="Harmonic longitude: natal longitude times N, mod 360")
    sign: domain.Sign
    degree_in_sign: float


class HarmonicsResponse(BaseModel):
    settings: HarmonicSettings
    time: TimeInfo
    location: LocationInfo
    harmonic: int
    points: list[HarmonicPointOut] = Field(description="Bodies in chart order, then Asc and MC")
    aspects: list[StaticAspectOut] = Field(description="Between harmonic positions")
    warnings: list[WarningOut]


HARMONIC_EXAMPLES: dict[str, Any] = {
    "fifth": {"summary": "Fifth harmonic chart", "value": {**_BIRTH, "harmonic": 5}},
    "seventh": {
        "summary": "Seventh harmonic, conjunctions only, 1.5° orb",
        "value": {
            **_BIRTH,
            "harmonic": 7,
            "aspects": ["conjunction"],
            "orbs": {"conjunction": 1.5},
        },
    },
}

_ANGLES = (ChartPoint.ASCENDANT, ChartPoint.MC)
_MIRRORS = frozenset({ChartPoint.SOUTH_NODE})


@router.post(
    "/harmonics",
    response_model=HarmonicsResponse,
    summary="Harmonic chart",
    responses=_ERRORS,
)
def harmonics(
    request: Request,
    response: Response,
    body: Annotated[HarmonicsRequest, Body(openapi_examples=HARMONIC_EXAMPLES)],
) -> HarmonicsResponse:
    """Every natal longitude multiplied by `harmonic` (mod 360), and the aspects between the
    harmonic positions: a conjunction in harmonic N is an aspect of 360°/N in the natal chart
    (ADR-0064). Harmonic charts have no houses."""
    response.headers["Cache-Control"] = "no-store"
    config = body.aspect_config()
    settings = body.chart_settings(config)
    n = natal(request, body, settings)
    c = n.chart
    points = [(b.point, b.position.longitude) for b in c.bodies] + [
        (a.point, a.position.longitude) for a in c.angles if a.point in _ANGLES
    ]
    placed, aspects = mid.calc_harmonic(
        points,
        body.harmonic,
        config,
        aspecting=frozenset(p for p, _ in points if p not in _MIRRORS),
    )
    return HarmonicsResponse(
        settings=HarmonicSettings(
            **options_fields(settings), **aspect_settings_fields(config), harmonic=body.harmonic
        ),
        time=TimeInfo.of(n.resolved, c.jd_ut),
        location=LocationInfo.of(n.located),
        harmonic=body.harmonic,
        points=[
            HarmonicPointOut(name=h.point, **ZodiacPoint.of(h.position).model_dump())
            for h in placed
        ],
        aspects=[StaticAspectOut.of(a) for a in aspects],
        warnings=warnings_out((n.resolved,), c.warnings),
    )
