"""Natal chart endpoint (ADR-0005, ADR-0007, ADR-0008, ADR-0017, ADR-0018)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel

from astroengine.api.v1.common import (
    MAX_YEAR,
    Angles,
    AspectOptions,
    AspectOut,
    AspectSettingsOut,
    BodyOut,
    ChartOptions,
    HousesOut,
    LocationInfo,
    LotOut,
    LunarPhaseOut,
    OptionsOut,
    SectOut,
    Subject,
    TimeInfo,
    WarningOut,
    aspect_settings_fields,
    factors_fields,
    natal,
    options_fields,
    warnings_out,
)

__all__ = ["CHART_EXAMPLES", "MAX_YEAR", "ChartRequest", "ChartResponse", "router"]

router = APIRouter(tags=["chart"])


class ChartRequest(AspectOptions, ChartOptions, Subject):
    """Birth time and place, calculation options and aspect selection (ADR-0017)."""


class Settings(AspectSettingsOut, OptionsOut):
    """Every option that applied, defaults included: resend them to reproduce the chart."""


class ChartResponse(BaseModel):
    settings: Settings
    time: TimeInfo
    location: LocationInfo
    bodies: list[BodyOut]
    angles: Angles
    houses: HousesOut
    sect: SectOut
    lots: list[LotOut]
    lunar_phase: LunarPhaseOut
    aspects: list[AspectOut]
    warnings: list[WarningOut]


# Request bodies offered by the interactive docs (/docs). Each one must be accepted as is
# (tests/api/test_chart.py runs them all).
CHART_EXAMPLES: dict[str, Any] = {
    "city": {
        "summary": "City name, local time",
        "value": {
            "datetime": "1991-02-27T08:00:00",
            "location": {"city": "Recife", "country": "BR"},
        },
    },
    "options": {
        "summary": "State to disambiguate, explicit offset, chosen aspects and orbs",
        "value": {
            "datetime": "1990-05-15T14:30:00",
            "utc_offset": "-03:00",
            "location": {"city": "Santa Maria", "country": "BR", "admin1": "Rio Grande do Sul"},
            "house_system": "koch",
            "aspects": ["conjunction", "opposition", "trine", "square", "sextile"],
            "orbs": {"conjunction": 8, "opposition": 8},
            "luminary_orb_bonus": 2,
        },
    },
    "coordinates": {
        "summary": "Coordinates, time in UTC",
        "value": {
            "datetime": "1990-05-15T17:30:00Z",
            "location": {"lat": -23.5505, "lon": -46.6333},
        },
    },
    "sidereal": {
        "summary": "Place id from /v1/geo/search, sidereal zodiac",
        "value": {
            "datetime": "1991-02-27T08:00:00",
            "location": {"geoname_id": 3390760},
            "zodiac": "sidereal",
            "ayanamsa": "lahiri",
        },
    },
}


@router.post(
    "/chart",
    response_model=ChartResponse,
    summary="Natal chart",
    responses={422: {"description": "Invalid request, ambiguous or unknown location, bad date"}},
)
def chart(
    request: Request,
    response: Response,
    body: Annotated[ChartRequest, Body(openapi_examples=CHART_EXAMPLES)],
) -> ChartResponse:
    """Positions, angles, houses and aspects for a birth time and place.

    An ambiguous city name answers 422 `ambiguous-location` with `candidates`; retry with a
    `geoname_id` or coordinates (ADR-0007). Ambiguous or nonexistent local times are resolved and
    reported in `warnings`, never rejected (ADR-0008).
    """
    # The response repeats birth data: no cache may keep it (ADR-0022).
    response.headers["Cache-Control"] = "no-store"
    settings = body.chart_settings(body.aspect_config())
    n = natal(request, body, settings)
    c = n.chart
    return ChartResponse(
        settings=Settings(**options_fields(settings), **aspect_settings_fields(settings.aspects)),
        time=TimeInfo.of(n.resolved, c.jd_ut),
        location=LocationInfo.of(n.located),
        bodies=[BodyOut.of(b) for b in c.bodies],
        angles=Angles.of(c.angles, c.factors),
        houses=HousesOut.of(c.houses),
        **factors_fields(c.factors),
        aspects=[AspectOut.of(a) for a in c.aspects],
        warnings=warnings_out((n.resolved,), c.warnings),
    )
