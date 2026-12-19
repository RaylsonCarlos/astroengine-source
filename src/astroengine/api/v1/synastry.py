"""Synastry, midpoint composite and Davison charts (ADR-0034, ADR-0038)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, model_validator

from astroengine import domain
from astroengine.api.v1.common import (
    Angles,
    AspectOptions,
    AspectOut,
    AspectPatternOut,
    AspectSettingsOut,
    BodyOut,
    ChartOptions,
    DeclinationAspectOut,
    FixedStarOut,
    HousesOut,
    Located,
    LocationInfo,
    LotOut,
    LunarPhaseOut,
    Natal,
    NatalExtraOptions,
    NatalExtraSettingsOut,
    NatalOut,
    OptionsOut,
    PatternOptions,
    PatternSettingsOut,
    SectOut,
    StaticAspectOut,
    Subject,
    TimeInfo,
    WarningOut,
    ZodiacPoint,
    aspect_settings_fields,
    factors_fields,
    located_at,
    natal,
    natal_extra_settings_fields,
    options_fields,
    pattern_settings_fields,
    time_info_at,
    warnings_out,
)
from astroengine.domain import synastry as syn

router = APIRouter(tags=["synastry"])

PAIR = {
    "first": {"datetime": "1991-02-27T08:00:00", "location": {"city": "Recife", "country": "BR"}},
    "second": {"datetime": "1988-07-01T17:00:00", "location": {"lat": -23.5505, "lon": -46.6333}},
}


class SynastryRequest(NatalExtraOptions, AspectOptions, ChartOptions):
    first: Subject
    second: Subject

    def settings(self, config: domain.AspectConfig) -> domain.ChartSettings:
        """Both charts' settings, asteroids, stars and declination aspects included (ADR-0063)."""
        return self.with_extras(self.chart_settings(config))


class PairSettings(NatalExtraSettingsOut, AspectSettingsOut, OptionsOut):
    pass


def pair_settings_fields(
    settings: domain.ChartSettings, config: domain.AspectConfig
) -> dict[str, Any]:
    return {
        **options_fields(settings),
        **aspect_settings_fields(config),
        **natal_extra_settings_fields(settings),
    }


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
    declination_aspects: list[DeclinationAspectOut] = Field(
        description="first = body of the first chart; empty unless requested (ADR-0059)"
    )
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
        SynastryRequest, Body(openapi_examples={"pair": {"summary": "Two births", "value": PAIR}})
    ],
) -> SynastryResponse:
    """Aspects between two charts and where each chart's points fall in the other's houses."""
    response.headers["Cache-Control"] = "no-store"
    config = body.aspect_config()
    settings = body.settings(config)
    a, b = natal(request, body.first, settings), natal(request, body.second, settings)
    result = syn.calc_synastry(a.chart, b.chart, config)
    return SynastryResponse(
        settings=PairSettings(**pair_settings_fields(settings, config)),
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
        declination_aspects=[DeclinationAspectOut.of(x) for x in result.declination_aspects],
        warnings=warnings_out((a.resolved, b.resolved), (*a.chart.warnings, *b.chart.warnings)),
    )


# --- composite -----------------------------------------------------------------------------


class CompositeBaseRequest(NatalExtraOptions, AspectOptions, ChartOptions):
    """The composite request without aspect patterns: its drawing and reading (ADR-0068)."""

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


class CompositeRequest(PatternOptions, CompositeBaseRequest):
    """Two births, the composite method and its options, and aspect patterns (ADR-0068)."""


class CompositeBaseSettings(NatalExtraSettingsOut, AspectSettingsOut, OptionsOut):
    method: syn.CompositeMethod
    composite_houses: syn.CompositeHouses | None
    davison_location: syn.DavisonLocation | None


class CompositeSettings(PatternSettingsOut, CompositeBaseSettings):
    pass


class SubjectInfo(BaseModel):
    time: TimeInfo
    location: LocationInfo

    @classmethod
    def of(cls, n: Natal) -> SubjectInfo:
        return cls(time=TimeInfo.of(n.resolved, n.chart.jd_ut), location=LocationInfo.of(n.located))


class CompositeBodyOut(BaseModel):
    name: domain.ChartPoint
    longitude: float
    sign: domain.Sign
    degree_in_sign: float
    house: int
    dignities: list[domain.Dignity] = Field(description="Essential dignities (ADR-0051)")


class MidpointCompositeOut(BaseModel):
    method: Literal["midpoint"] = "midpoint"
    bodies: list[CompositeBodyOut]
    angles: Angles
    houses: HousesOut
    sect: SectOut
    lots: list[LotOut]
    lunar_phase: LunarPhaseOut
    aspects: list[StaticAspectOut]
    fixed_stars: list[FixedStarOut] = Field(
        description="Stars (at the mean of the two births) conjunct a composite point (ADR-0063)"
    )
    declination_aspects: list[DeclinationAspectOut] = Field(
        description="Always empty: composite points have no declination (ADR-0063)"
    )
    aspect_patterns: list[AspectPatternOut] = Field(
        description="As in /v1/chart, over the composite points (ADR-0068)"
    )


class DavisonOut(BaseModel):
    method: Literal["davison"] = "davison"
    time: TimeInfo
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
    aspect_patterns: list[AspectPatternOut] = Field(description="As in /v1/chart (ADR-0068)")


class CompositeResponse(BaseModel):
    settings: CompositeSettings
    first: SubjectInfo
    second: SubjectInfo
    composite: MidpointCompositeOut | DavisonOut = Field(discriminator="method")
    warnings: list[WarningOut]


COMPOSITE_EXAMPLES: dict[str, Any] = {
    "midpoint": {"summary": "Midpoint composite", "value": PAIR},
    "davison": {"summary": "Davison chart", "value": {**PAIR, "method": "davison"}},
}


@router.post("/composite", response_model=CompositeResponse, summary="Composite chart")
def composite(
    request: Request,
    response: Response,
    body: Annotated[CompositeRequest, Body(openapi_examples=COMPOSITE_EXAMPLES)],
) -> CompositeResponse:
    """Midpoint composite (default) or Davison chart of two births."""
    response.headers["Cache-Control"] = "no-store"
    c = calc_composite(request, body)
    a, b = c.first, c.second
    out: MidpointCompositeOut | DavisonOut
    if c.midpoint is not None:
        m = c.midpoint
        out = MidpointCompositeOut(
            bodies=[
                CompositeBodyOut(
                    name=x.point,
                    **ZodiacPoint.of(x.position).model_dump(),
                    house=x.house,
                    dignities=list(x.dignities),
                )
                for x in m.bodies
            ],
            angles=Angles.of(m.angles, m.factors),
            houses=HousesOut.of(m.houses),
            **factors_fields(m.factors),
            aspects=[StaticAspectOut.of(x) for x in m.aspects],
            fixed_stars=[FixedStarOut.of(s) for s in m.fixed_stars],
            declination_aspects=[],
            aspect_patterns=[AspectPatternOut.of(p) for p in m.aspect_patterns],
        )
    else:
        assert c.davison is not None and c.davison_place is not None
        jd, chart = c.davison
        out = DavisonOut(
            time=time_info_at(jd, c.davison_place.zone),
            location=LocationInfo.of(c.davison_place),
            bodies=[BodyOut.of(x) for x in chart.bodies],
            angles=Angles.of(chart.angles, chart.factors),
            houses=HousesOut.of(chart.houses),
            **factors_fields(chart.factors),
            aspects=[AspectOut.of(x) for x in chart.aspects],
            fixed_stars=[FixedStarOut.of(s) for s in chart.fixed_stars],
            declination_aspects=[DeclinationAspectOut.of(x) for x in chart.declination_aspects],
            aspect_patterns=[AspectPatternOut.of(p) for p in chart.aspect_patterns],
        )
    settings = c.settings_out()
    assert isinstance(settings, CompositeSettings)  # a CompositeRequest has pattern options
    return CompositeResponse(
        settings=settings,
        first=SubjectInfo.of(a),
        second=SubjectInfo.of(b),
        composite=out,
        warnings=c.warnings(),
    )


@dataclass(frozen=True, slots=True)
class CompositeCalc:
    """A composite request resolved and calculated, shared with its interpretation (ADR-0048)."""

    body: CompositeBaseRequest
    config: domain.AspectConfig
    settings: domain.ChartSettings
    first: Natal
    second: Natal
    houses_method: syn.CompositeHouses | None
    davison_location: syn.DavisonLocation | None
    midpoint: syn.Composite | None = None
    davison: tuple[float, domain.Chart] | None = None
    davison_place: Located | None = None

    def settings_out(self) -> CompositeBaseSettings:
        fields = {
            **pair_settings_fields(self.settings, self.config),
            "method": self.body.method,
            "composite_houses": self.houses_method,
            "davison_location": self.davison_location,
        }
        if isinstance(self.body, PatternOptions):
            return CompositeSettings(**fields, **pattern_settings_fields(self.settings))
        return CompositeBaseSettings(**fields)

    def warnings(self) -> list[WarningOut]:
        if self.midpoint is not None:
            extra = self.midpoint.warnings
        else:
            assert self.davison is not None
            extra = self.davison[1].warnings
        return warnings_out(
            (self.first.resolved, self.second.resolved),
            (*self.first.chart.warnings, *self.second.chart.warnings, *extra),
        )


def calc_composite(request: Request, body: CompositeBaseRequest) -> CompositeCalc:
    config = body.aspect_config()
    settings = body.with_extras(body.chart_settings(config))
    if isinstance(body, PatternOptions):
        settings = body.with_patterns(settings)
    a, b = natal(request, body.first, settings), natal(request, body.second, settings)
    if body.method is syn.CompositeMethod.MIDPOINT:
        houses_method = body.composite_houses or syn.CompositeHouses.DERIVED
        m = syn.calc_composite(
            a.chart, a.located.point, b.chart, b.located.point, houses_method, settings
        )
        return CompositeCalc(body, config, settings, a, b, houses_method, None, midpoint=m)
    davison_location = body.davison_location or syn.DavisonLocation.GREAT_CIRCLE
    jd, point, chart = syn.calc_davison(
        a.chart, a.located.point, b.chart, b.located.point, davison_location, settings
    )
    return CompositeCalc(
        body,
        config,
        settings,
        a,
        b,
        None,
        davison_location,
        davison=(jd, chart),
        davison_place=located_at(point),
    )
