"""Natal chart endpoint (ADR-0005, ADR-0007, ADR-0008, ADR-0017, ADR-0018)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field

from astroengine import domain
from astroengine.api.v1.common import (
    MAX_YEAR,
    AlcocodenOut,
    AlmutenOut,
    Angles,
    AntisciaOptions,
    AntisciaOut,
    AntisciaSettingsOut,
    AspectOptions,
    AspectOut,
    AspectPatternOut,
    AspectSettingsOut,
    BodyOut,
    ChartOptions,
    DeclinationAspectOut,
    DignityOptions,
    DignitySettingsOut,
    EssentialDignityOut,
    FixedStarOut,
    HousesOut,
    HylegOptions,
    HylegOut,
    HylegSettingsOut,
    LocationInfo,
    LotOut,
    LunarPhaseOut,
    NatalExtraOptions,
    NatalExtraSettingsOut,
    OptionsOut,
    PatternOptions,
    PatternSettingsOut,
    PrenatalSyzygyOut,
    ReceptionOut,
    SectOut,
    Subject,
    TimeInfo,
    VoidOptions,
    VoidPeriodOut,
    WarningOut,
    aspect_settings_fields,
    factors_fields,
    hyleg_fields,
    natal,
    natal_extra_settings_fields,
    natal_void,
    options_fields,
    pattern_settings_fields,
    receptions_fields,
    warnings_out,
)
from astroengine.domain import dignities as dg
from astroengine.domain import hyleg as hy
from astroengine.domain import receptions as rc
from astroengine.domain import void_of_course as vc

__all__ = [
    "CHART_EXAMPLES",
    "MAX_YEAR",
    "ChartRequest",
    "ChartResponse",
    "NatalRequest",
    "NatalSettings",
    "router",
]

router = APIRouter(tags=["chart"])


class NatalRequest(NatalExtraOptions, AspectOptions, ChartOptions, Subject):
    """Birth time and place, calculation options and aspect selection (ADR-0017); shared with
    the chart drawing, which has no aspect patterns (ADR-0068)."""

    def natal_settings(self) -> domain.ChartSettings:
        """Every option of the request, natal extras included (ADR-0059, ADR-0060)."""
        return self.with_extras(self.chart_settings(self.aspect_config()))


class ChartRequest(
    HylegOptions, AntisciaOptions, DignityOptions, VoidOptions, PatternOptions, NatalRequest
):
    """The natal request plus aspect patterns (ADR-0068), the void Moon (ADR-0069) and the
    traditional dignity tables (ADR-0072), antiscia (ADR-0074) and the hyleg (ADR-0075)."""

    def natal_settings(self) -> domain.ChartSettings:
        return self.with_patterns(super().natal_settings())


class NatalSettings(NatalExtraSettingsOut, AspectSettingsOut, OptionsOut):
    """Every option that applied, defaults included: resend them to reproduce the chart."""


class Settings(
    HylegSettingsOut, AntisciaSettingsOut, DignitySettingsOut, PatternSettingsOut, NatalSettings
):
    """As NatalSettings, plus the aspect patterns (ADR-0068), the void definition (ADR-0069)
    and the dignity tables (ADR-0072)."""

    void_definition: vc.VoidDefinition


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
    aspect_patterns: list[AspectPatternOut] = Field(
        description="Grand trines, T-squares, stellia and other patterns of the chart's own "
        "aspects; empty when none or turned off (ADR-0068)"
    )
    void_of_course: VoidPeriodOut | None = Field(
        description="The void-of-course Moon period containing the birth; null if the Moon "
        "was not void (ADR-0069)"
    )
    essential_dignities: list[EssentialDignityOut] = Field(
        description="Triplicity, term, face, score and peregrine of the seven traditional "
        "planets (ADR-0072)"
    )
    almuten: AlmutenOut = Field(description="Almuten of the chart (ADR-0072)")
    prenatal_syzygy: PrenatalSyzygyOut = Field(
        description="The last new or full moon before the birth (ADR-0078)"
    )
    receptions: list[ReceptionOut] = Field(
        description="Planets in mutual reception; domiciles follow `rulership` (ADR-0074)"
    )
    antiscia: list[AntisciaOut] = Field(
        description="Points on another point's antiscion or contra-antiscion, by orb; empty "
        "when off (ADR-0074)"
    )
    hyleg: HylegOut | None = Field(
        description="The hyleg (ADR-0075, ADR-0088); no lifespan. Null only when Bonatti's "
        "method finds none"
    )
    alcocoden: AlcocodenOut = Field(description="The planet ruling the hyleg (ADR-0075)")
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
    void, void_warnings = natal_void(c, body.void_definition)
    essential = dg.essential_dignities(c, body.dignity_scheme(), n.located.point)
    linked = rc.chart_receptions(c, body.antiscia_orb_or_none())
    giver = hy.find_hyleg(c, essential, body.hyleg_method)
    return ChartResponse(
        settings=Settings(
            **options_fields(settings),
            **aspect_settings_fields(settings.aspects),
            **natal_extra_settings_fields(settings),
            **pattern_settings_fields(settings),
            void_definition=body.void_definition,
            triplicities=body.triplicities,
            terms=body.terms,
            syzygy_degree=body.syzygy_degree,
            antiscia=body.antiscia,
            antiscia_orb=body.antiscia_orb,
            hyleg_method=body.hyleg_method,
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
        aspect_patterns=[AspectPatternOut.of(p) for p in c.aspect_patterns],
        void_of_course=None if void is None else VoidPeriodOut.of(void, n.located.zone),
        essential_dignities=[EssentialDignityOut.of(p) for p in essential.planets],
        almuten=AlmutenOut.of(essential.almuten, n.located.zone),
        prenatal_syzygy=PrenatalSyzygyOut.of(essential.almuten.syzygy, c, n.located.zone),
        **receptions_fields(linked),
        **hyleg_fields(giver),
        warnings=warnings_out((n.resolved,), (*c.warnings, *void_warnings)),
    )
