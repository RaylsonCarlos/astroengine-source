"""Natal interpretation endpoint (ADR-0044)."""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, model_validator

from astroengine import domain, interpretation
from astroengine.api.v1.common import (
    MAX_ORB,
    AspectOptions,
    AspectSettingsOut,
    ChartOptions,
    LocationInfo,
    OptionsOut,
    Subject,
    TimeInfo,
    WarningOut,
    aspect_settings_fields,
    natal,
    options_fields,
    warnings_out,
)
from astroengine.domain import AspectType

__all__ = ["INTERPRETATION_EXAMPLES", "InterpretationRequest", "InterpretationResponse", "router"]

router = APIRouter(tags=["interpretation"])


class MajorAspectOptions(AspectOptions):
    """The five majors, natal orbs (ADR-0006): the catalog has texts for these only."""

    DEFAULT_ASPECTS: ClassVar[tuple[AspectType, ...]] = domain.MAJOR_ASPECTS

    aspects: list[AspectType] | None = Field(
        default=None, description="Major aspects to interpret; default all five"
    )
    orbs: dict[AspectType, Annotated[float, Field(ge=0, le=MAX_ORB)]] = Field(
        default_factory=dict, description="Per-aspect orb overrides in degrees; default natal"
    )

    @model_validator(mode="after")
    def _majors_only(self) -> Self:
        minor = [a for a in self.selected_aspects() if a not in domain.MAJOR_ASPECTS]
        if minor:
            raise ValueError(f"only major aspects have interpretation texts: {minor}")
        return self


class InterpretationRequest(MajorAspectOptions, ChartOptions, Subject):
    """The chart request (ADR-0017), major aspects only, and the language of the texts."""

    language: interpretation.Language = Field(
        default=interpretation.Language.PT_BR, description="Language of the texts"
    )


class Settings(AspectSettingsOut, OptionsOut):
    """Every option that applied, defaults included."""

    language: interpretation.Language


class SectionOut(BaseModel):
    kind: interpretation.SectionKind
    title: str
    text: str
    name: domain.ChartPoint | None = Field(
        default=None,
        description="The body, node or angle, as `name` in /v1/chart (kinds *_in_sign, *_in_house)",
    )
    sign: domain.Sign | None = None
    house: int | None = None
    first: domain.ChartPoint | None = Field(default=None, description="Aspects")
    second: domain.ChartPoint | None = None
    aspect: AspectType | None = None
    orb: float | None = None
    element: str | None = Field(default=None, description="Balance: fire, earth, air, water")
    modality: str | None = Field(default=None, description="Balance: cardinal, fixed, mutable")
    quality: interpretation.BalanceQuality | None = Field(
        default=None, description="Balance: emphasized or absent"
    )

    @classmethod
    def of(cls, s: interpretation.Section) -> SectionOut:
        return cls(
            kind=s.kind,
            title=s.title,
            text=s.text,
            name=s.point,
            sign=s.sign,
            house=s.house,
            first=s.first,
            second=s.second,
            aspect=s.aspect,
            orb=s.orb,
            element=s.element,
            modality=s.modality,
            quality=s.quality,
        )


class InterpretationResponse(BaseModel):
    settings: Settings
    time: TimeInfo
    location: LocationInfo
    sections: list[SectionOut]
    warnings: list[WarningOut]


INTERPRETATION_EXAMPLES: dict[str, Any] = {
    "city": {
        "summary": "City name, local time",
        "value": {
            "datetime": "1991-02-27T08:00:00",
            "location": {"city": "Recife", "country": "BR"},
        },
    },
    "options": {
        "summary": "Coordinates, Koch houses, tighter orbs",
        "value": {
            "datetime": "1990-05-15T17:30:00Z",
            "location": {"lat": -23.5505, "lon": -46.6333},
            "house_system": "koch",
            "orbs": {"conjunction": 6, "opposition": 6},
            "language": "pt-BR",
        },
    },
}


@router.post(
    "/interpretation",
    response_model=InterpretationResponse,
    response_model_exclude_none=True,
    summary="Natal interpretation",
    responses={422: {"description": "Invalid request, ambiguous or unknown location, bad date"}},
)
def interpret(
    request: Request,
    response: Response,
    body: Annotated[InterpretationRequest, Body(openapi_examples=INTERPRETATION_EXAMPLES)],
) -> InterpretationResponse:
    """Texts for the chart's factors: element and modality balance, Ascendant and Midheaven
    signs, each planet's sign and house, the north node, and major aspects by increasing orb.

    Texts are fixed and original (the same chart always gives the same text) and describe
    tendencies, not predictions.
    """
    response.headers["Cache-Control"] = "no-store"  # birth data (ADR-0022)
    settings = body.chart_settings(body.aspect_config())
    n = natal(request, body, settings)
    sections = interpretation.interpret(n.chart, interpretation.catalog(body.language))
    return InterpretationResponse(
        settings=Settings(
            **options_fields(settings),
            **aspect_settings_fields(settings.aspects),
            language=body.language,
        ),
        time=TimeInfo.of(n.resolved, n.chart.jd_ut),
        location=LocationInfo.of(n.located),
        sections=[SectionOut.of(s) for s in sections],
        warnings=warnings_out((n.resolved,), n.chart.warnings),
    )
