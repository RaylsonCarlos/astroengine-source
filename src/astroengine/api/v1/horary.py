"""Horary charts (ADR-0081, ADR-0082)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field

from astroengine import domain, interpretation
from astroengine.api.v1.common import (
    AspectOut,
    ChartOptions,
    DignityOptions,
    DignitySettingsOut,
    Instant,
    NatalOut,
    OptionsOut,
    Strict,
    Subject,
    WarningOut,
    natal,
    natal_void,
    options_fields,
    warnings_out,
)
from astroengine.api.v1.common import Natal as NatalCalc
from astroengine.api.v1.interpretation import SectionOut
from astroengine.api.v1.planetary_hours import hour_at
from astroengine.domain import AspectType
from astroengine.domain import dignities as dg
from astroengine.domain import horary as hz
from astroengine.domain import planetary_hours as ph
from astroengine.domain import void_of_course as vc
from astroengine.engine import HouseSystem

router = APIRouter()


class HoraryOptions(Strict):
    """What the horary reading needs besides the chart (ADR-0081, ADR-0082)."""

    quesited_house: int | None = Field(
        default=None,
        ge=1,
        le=12,
        description="The house of the matter asked about (1: the querent); its ruler is the "
        "quesited. Null: no quesited and no perfection search",
    )
    perfection_limit: hz.PerfectionLimit = Field(
        default=hz.PerfectionLimit.SIGN,
        description="sign: perfection only before either significator leaves its sign (Lilly); "
        f"none: up to {hz.MAX_DAYS:.0f} days",
    )
    void_definition: vc.VoidDefinition = Field(
        default=vc.VoidDefinition.TRADITIONAL,
        description="Planets whose aspects end a void Moon; traditional (Sun to Saturn) here",
    )


class HoraryRequest(HoraryOptions, DignityOptions, ChartOptions, Subject):
    """The moment and place of the question; Lilly's houses and rulers by default."""

    house_system: HouseSystem = HouseSystem.REGIOMONTANUS
    rulership: domain.Rulership = Field(
        default=domain.Rulership.TRADITIONAL,
        description="Sign rulers for the significators; traditional by default in horary",
    )


class HorarySettings(DignitySettingsOut, OptionsOut):
    """Every option that applied, defaults included."""

    quesited_house: int | None
    perfection_limit: hz.PerfectionLimit
    void_definition: vc.VoidDefinition


class ConsiderationOut(BaseModel):
    code: hz.Consideration
    present: bool


class HourOut(BaseModel):
    ruler: domain.ChartPoint = Field(description="Ruler of the seasonal planetary hour")
    agrees: bool = Field(description="Same planet, triplicity or nature as the Ascendant ruler")
    start: Instant
    end: Instant


class PlanetConditionOut(BaseModel):
    point: domain.ChartPoint
    house: int
    angularity: hz.Angularity
    retrograde: bool
    speed_ratio: float = Field(description="|daily motion| / mean daily motion")
    solar: hz.SolarCondition | None = Field(description="Null for the Sun")
    score: int = Field(description="Essential dignity score (ADR-0072)")
    dignities: list[dg.EssentialDignity]


class SignificatorOut(BaseModel):
    role: hz.Role
    planet: domain.ChartPoint
    house: int | None = Field(description="The house it signifies; null for the Moon")


class CurrentAspectOut(BaseModel):
    type: AspectType
    orb: float
    motion: domain.AspectMotion


class PerfectionEventOut(BaseModel):
    kind: hz.Outcome
    time: Instant
    aspect: AspectType | None
    planet: domain.ChartPoint | None = Field(
        description="The third planet, or the one that stations (refranation)"
    )


class PerfectionOut(BaseModel):
    first: domain.ChartPoint
    second: domain.ChartPoint
    current: CurrentAspectOut | None = Field(description="The aspect now within moieties")
    outcome: hz.Outcome
    events: list[PerfectionEventOut]


class MoonAspectOut(BaseModel):
    planet: domain.ChartPoint
    type: AspectType
    time: Instant


class MoonCourseOut(BaseModel):
    last: MoonAspectOut | None = Field(description="Her last exact aspect in this sign")
    next: list[MoonAspectOut] = Field(description="Her exact aspects before leaving the sign")
    sign_exit: Instant


class HoraryResponse(BaseModel):
    settings: HorarySettings
    chart: NatalOut
    aspects: list[AspectOut]
    radical: bool = Field(description="No consideration before judgment is present")
    considerations: list[ConsiderationOut]
    hour: HourOut
    planets: list[PlanetConditionOut]
    significators: list[SignificatorOut]
    shared_ruler: bool = Field(description="The querent and the quesited share a ruler")
    perfection: PerfectionOut | None
    moon: MoonCourseOut
    warnings: list[WarningOut]


@dataclass(frozen=True, slots=True)
class HoraryCalc:
    natal: NatalCalc
    horary: hz.Horary
    hour: ph.PlanetaryHour
    warnings: list[WarningOut]

    @property
    def zone(self) -> str:
        return self.natal.located.zone


def run(request: Request, body: HoraryRequest) -> HoraryCalc:
    settings = body.chart_settings()
    n = natal(request, body, settings)
    c = n.chart
    essential = dg.essential_dignities(c, body.dignity_scheme(), n.located.point)
    void, void_warnings = natal_void(c, body.void_definition)
    hour, hour_warnings = hour_at(n.located, c.jd_ut)
    reading, sky_warnings = hz.read(
        c, essential, hour.ruler, void, body.quesited_house, body.perfection_limit
    )
    known = {w.code for w in c.warnings}
    extra = (*void_warnings, *(w for w in sky_warnings if w.code not in known))
    warnings = warnings_out((n.resolved,), (*c.warnings, *extra))
    warnings += [w for w in hour_warnings if w not in warnings]
    return HoraryCalc(n, reading, hour, warnings)


def _settings(body: HoraryRequest, settings: domain.ChartSettings) -> HorarySettings:
    return HorarySettings(
        **options_fields(settings),
        triplicities=body.triplicities,
        terms=body.terms,
        syzygy_degree=body.syzygy_degree,
        quesited_house=body.quesited_house,
        perfection_limit=body.perfection_limit,
        void_definition=body.void_definition,
    )


def _perfection(p: hz.Perfection | None, zone: str) -> PerfectionOut | None:
    if p is None:
        return None
    return PerfectionOut(
        first=p.first,
        second=p.second,
        current=None
        if p.current is None
        else CurrentAspectOut(type=p.current.aspect, orb=p.current.orb, motion=p.current.motion),
        outcome=p.outcome,
        events=[
            PerfectionEventOut(
                kind=e.kind, time=Instant.of(e.jd_ut, zone), aspect=e.aspect, planet=e.planet
            )
            for e in p.events
        ],
    )


def _moon_aspect(m: hz.MoonAspect, zone: str) -> MoonAspectOut:
    return MoonAspectOut(planet=m.planet, type=m.aspect, time=Instant.of(m.jd_ut, zone))


HORARY_EXAMPLES: dict[str, Any] = {
    "question": {
        "summary": "A question about a partner (7th house)",
        "value": {
            "datetime": "2026-12-19T12:00:00",
            "location": {"lat": -8.05, "lon": -34.9},
            "quesited_house": 7,
        },
    },
}


@router.post(
    "/horary",
    response_model=HoraryResponse,
    summary="Horary chart",
    tags=["horary"],
)
def horary(
    request: Request,
    response: Response,
    body: Annotated[HoraryRequest, Body(openapi_examples=HORARY_EXAMPLES)],
) -> HoraryResponse:
    """The chart of a question with Lilly's considerations before judgment, the planetary hour,
    the planets' accidental condition, the significators and, with `quesited_house`, how they
    come together: perfection, translation, collection, prohibition or refranation (ADR-0081,
    ADR-0082). Regiomontanus houses and traditional rulers by default."""
    response.headers["Cache-Control"] = "no-store"
    c = run(request, body)
    h, zone, chart = c.horary, c.zone, c.natal.chart
    hour = c.hour
    return HoraryResponse(
        settings=_settings(body, chart.settings),
        chart=c.natal.out(),
        aspects=[AspectOut.of(a) for a in chart.aspects],
        radical=h.radical,
        considerations=[ConsiderationOut(code=k, present=v) for k, v in h.considerations],
        hour=HourOut(
            ruler=hour.ruler,
            agrees=h.hour.agrees,
            start=Instant.of(hour.start_jd, zone),
            end=Instant.of(hour.end_jd, zone),
        ),
        planets=[
            PlanetConditionOut(
                point=p.point,
                house=p.house,
                angularity=p.angularity,
                retrograde=p.retrograde,
                speed_ratio=p.speed_ratio,
                solar=p.solar,
                score=p.score,
                dignities=list(p.dignities),
            )
            for p in h.planets
        ],
        significators=[
            SignificatorOut(role=s.role, planet=s.planet, house=s.house) for s in h.significators
        ],
        shared_ruler=h.shared_ruler,
        perfection=_perfection(h.perfection, zone),
        moon=MoonCourseOut(
            last=None if h.moon.last is None else _moon_aspect(h.moon.last, zone),
            next=[_moon_aspect(m, zone) for m in h.moon.next],
            sign_exit=Instant.of(h.moon.sign_exit_jd, zone),
        ),
        warnings=c.warnings,
    )


class HoraryInterpretationRequest(HoraryRequest):
    language: interpretation.Language = Field(
        default=interpretation.Language.PT_BR, description="Language of the texts"
    )


class HoraryInterpretationResponse(BaseModel):
    settings: HorarySettings
    sections: list[SectionOut]
    warnings: list[WarningOut]


@router.post(
    "/interpretation/horary",
    response_model=HoraryInterpretationResponse,
    response_model_exclude_none=True,
    summary="Texts for a horary chart",
    tags=["interpretation"],
)
def interpret_horary(
    request: Request,
    response: Response,
    body: Annotated[HoraryInterpretationRequest, Body(openapi_examples=HORARY_EXAMPLES)],
) -> HoraryInterpretationResponse:
    """A section per consideration present, then the quesited house and the perfection outcome
    (ADR-0081, ADR-0082)."""
    response.headers["Cache-Control"] = "no-store"
    c = run(request, body)
    sections = interpretation.interpret_horary(c.horary, interpretation.catalog(body.language))
    return HoraryInterpretationResponse(
        settings=_settings(body, c.natal.chart.settings),
        sections=[SectionOut.of(s, c.zone) for s in sections],
        warnings=c.warnings,
    )


__all__ = ["HoraryRequest", "router"]
