"""Natal chart endpoint (ADR-0005, ADR-0007, ADR-0008, ADR-0017, ADR-0018)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field

from astroengine import domain
from astroengine.api.v1.common import (
    MAX_YEAR,
    Angles,
    AspectOptions,
    AspectOut,
    AspectSettingsOut,
    BodyOut,
    ChartOptions,
    DeclinationAspectOut,
    FixedStarOut,
    HousesOut,
    LocationInfo,
    LotOut,
    LunarPhaseOut,
    NatalExtraOptions,
    NatalExtraSettingsOut,
    OptionsOut,
    SectOut,
    Subject,
    TimeInfo,
    WarningOut,
    aspect_settings_fields,
    factors_fields,
    natal,
    natal_extra_settings_fields,
    options_fields,
    warnings_out,
)

__all__ = ["CHART_EXAMPLES", "MAX_YEAR", "ChartRequest", "ChartResponse", "router"]

router = APIRouter(tags=["chart"])


class ChartRequest(NatalExtraOptions, AspectOptions, ChartOptions, Subject):
    """Birth time and place, calculation options and aspect selection (ADR-0017)."""

    def natal_settings(self) -> domain.ChartSettings:
        """Every option of the request, natal extras included (ADR-0059, ADR-0060)."""
        return self.with_extras(self.chart_settings(self.aspect_config()))


class Settings(NatalExtraSettingsOut, AspectSettingsOut, OptionsOut):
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
    declination_aspects: list[DeclinationAspectOut] = Field(
        description="Parallels and contraparallels between bodies; empty unless requested"
    )
    fixed_stars: list[FixedStarOut] = Field(
        description="Stars conjunct a body or angle; empty unless requested (ADR-0060)"
    )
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
            "declination_aspects": ["parallel", "contraparallel"],
            "asteroids": ["ceres", "pallas", "juno", "vesta"],
            "fixed_stars": True,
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
    settings = body.natal_settings()
    n = natal(request, body, settings)
    c = n.chart
    return ChartResponse(
        settings=Settings(
            **options_fields(settings),
            **aspect_settings_fields(settings.aspects),
            **natal_extra_settings_fields(settings),
        ),
        time=TimeInfo.of(n.resolved, c.jd_ut),
        location=LocationInfo.of(n.located),
        bodies=[BodyOut.of(b) for b in c.bodies],
        angles=Angles.of(c.angles, c.factors),
        houses=HousesOut.of(c.houses),
        **factors_fields(c.factors),
        aspects=[AspectOut.of(a) for a in c.aspects],
        declination_aspects=[DeclinationAspectOut.of(a) for a in c.declination_aspects],
        fixed_stars=[FixedStarOut.of(s) for s in c.fixed_stars],
        warnings=warnings_out((n.resolved,), c.warnings),
    )
