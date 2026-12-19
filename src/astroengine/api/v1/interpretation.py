"""Natal interpretation endpoint (ADR-0044)."""

from __future__ import annotations

from typing import Annotated, Any, ClassVar

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field

from astroengine import domain, interpretation
from astroengine.api.v1.common import (
    MAX_ORB,
    AntisciaOptions,
    AntisciaSettingsOut,
    AspectOptions,
    AspectSettingsOut,
    ChartOptions,
    DignityOptions,
    DignitySettingsOut,
    HylegOptions,
    HylegSettingsOut,
    Instant,
    LocationInfo,
    NatalExtraOptions,
    NatalExtraSettingsOut,
    OptionsOut,
    PatternOptions,
    PatternSettingsOut,
    Subject,
    TimeInfo,
    VoidOptions,
    WarningOut,
    aspect_settings_fields,
    instant,
    natal,
    natal_extra_settings_fields,
    natal_void,
    options_fields,
    pattern_settings_fields,
    warnings_out,
)
from astroengine.domain import AspectType
from astroengine.domain import dignities as dg
from astroengine.domain import hyleg as hy
from astroengine.domain import receptions as rc
from astroengine.domain import void_of_course as vc
from astroengine.domain.lunations import LunationPhase

__all__ = [
    "INTERPRETATION_EXAMPLES",
    "InterpretationRequest",
    "InterpretationResponse",
    "SectionOut",
    "router",
]

router = APIRouter(tags=["interpretation"])


class NatalAspectOptions(AspectOptions):
    """Default the five majors, natal orbs (ADR-0006); minors on request (ADR-0047)."""

    DEFAULT_ASPECTS: ClassVar[tuple[AspectType, ...]] = domain.MAJOR_ASPECTS

    aspects: list[AspectType] | None = Field(
        default=None, description="Aspects to interpret; default the five majors"
    )
    orbs: dict[AspectType, Annotated[float, Field(ge=0, le=MAX_ORB)]] = Field(
        default_factory=dict, description="Per-aspect orb overrides in degrees; default natal"
    )


class InterpretationRequest(
    HylegOptions,
    AntisciaOptions,
    DignityOptions,
    VoidOptions,
    PatternOptions,
    NatalExtraOptions,
    NatalAspectOptions,
    ChartOptions,
    Subject,
):
    """The chart request (ADR-0017), the language of the texts and the rulership scheme."""

    language: interpretation.Language = Field(
        default=interpretation.Language.PT_BR, description="Language of the texts"
    )


class Settings(
    HylegSettingsOut,
    AntisciaSettingsOut,
    DignitySettingsOut,
    PatternSettingsOut,
    NatalExtraSettingsOut,
    AspectSettingsOut,
    OptionsOut,
):
    """Every option that applied, defaults included."""

    language: interpretation.Language
    void_definition: vc.VoidDefinition


class SectionOut(BaseModel):
    kind: interpretation.SectionKind
    title: str
    text: str
    name: domain.ChartPoint | None = Field(
        default=None,
        description="The point, as `name` in /v1/chart (kinds *_in_sign, *_in_house)",
    )
    point: domain.ChartPoint | None = Field(
        default=None, description="synastry_overlay: the point, as in /v1/synastry overlays"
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
    ruler: domain.ChartPoint | None = Field(
        default=None, description="house_ruler: the ruler of the sign on the cusp of `house`"
    )
    ruler_house: int | None = Field(default=None, description="house_ruler: the ruler's house")
    transiting: domain.ChartPoint | None = Field(
        default=None, description="transit_*: the transiting body"
    )
    natal: domain.ChartPoint | None = Field(
        default=None, description="transit_aspect: the natal point"
    )
    motion: domain.AspectMotion | None = Field(
        default=None, description="transit_aspect (snapshot): applying or separating"
    )
    owner: interpretation.Owner | None = Field(
        default=None, description="synastry_overlay: whose point falls in the other's `house`"
    )
    time: Instant | None = Field(
        default=None, description="Transit search and lunations: the exact moment"
    )
    dignity: domain.Dignity | None = Field(default=None, description="dignity (ADR-0053)")
    sect: domain.SectName | None = Field(default=None, description="sect: day or night")
    phase: domain.LunarPhaseName | LunationPhase | None = Field(
        default=None,
        description="lunar_phase: one of the eight phases; lunation_in_house: new or full",
    )
    declination_aspect: domain.DeclinationType | None = Field(
        default=None, description="declination_aspect: parallel or contraparallel (ADR-0059)"
    )
    star: domain.FixedStar | None = Field(
        default=None, description="fixed_star: the star conjunct `name` (ADR-0060)"
    )
    start: Instant | None = Field(
        default=None,
        description="transit_window: entering orb, absent if already in orb at the search "
        "start; firdaria_period, releasing_period: when the period starts",
    )
    end: Instant | None = Field(
        default=None,
        description="transit_window: leaving orb, absent if still in orb at the search end; "
        "firdaria_period, releasing_period: when the period ends",
    )
    exact: list[Instant] | None = Field(
        default=None, description="transit_window: exact hits inside the window, possibly none"
    )
    retrograde_passes: bool | None = Field(
        default=None, description="transit_window: some exact hit with the body retrograde"
    )
    sub_lord: domain.ChartPoint | None = Field(
        default=None, description="firdaria_period: the sub-period's lord (ADR-0065)"
    )
    level: int | None = Field(default=None, description="releasing_period: 1 or 2")
    lot: str | None = Field(
        default=None, description="releasing_period: spirit or fortune; lot_in_house: the lot"
    )
    angle_from_fortune: int | None = Field(
        default=None, description="releasing_period: 1, 4, 7 or 10 for a peak"
    )
    loosing_of_bond: bool | None = Field(
        default=None, description="releasing_period: jumped to the opposite sign"
    )
    promissor: domain.ChartPoint | None = Field(
        default=None, description="direction: the point directed (ADR-0066)"
    )
    significator: domain.ChartPoint | None = Field(
        default=None, description="direction: ascendant or mc"
    )
    direction_motion: str | None = Field(default=None, description="direction: direct or converse")
    arc: float | None = Field(default=None, description="direction: degrees of right ascension")
    age: float | None = Field(default=None, description="direction: years after birth")
    pattern: domain.PatternType | None = Field(
        default=None, description="aspect_pattern: the pattern (ADR-0068)"
    )
    points: list[domain.ChartPoint] | None = Field(
        default=None, description="aspect_pattern: its points, in chart order"
    )
    apex: domain.ChartPoint | None = Field(
        default=None, description="aspect_pattern: the apex of a T-square, yod or kite"
    )
    last_body: domain.ChartPoint | None = Field(
        default=None,
        description="void_of_course: the planet of the Moon's last exact aspect (`aspect`) "
        "before the period; absent if none (ADR-0069)",
    )
    reception: rc.ReceptionKind | None = Field(
        default=None, description="mutual_reception: domicile, exaltation or mixed (ADR-0074)"
    )
    antiscia: rc.AntisciaType | None = Field(
        default=None, description="antiscion: antiscion or contra_antiscion (ADR-0074)"
    )
    consideration: str | None = Field(
        default=None, description="horary_consideration: its code (ADR-0081)"
    )
    outcome: str | None = Field(
        default=None,
        description="horary_perfection: perfection, translation, collection, prohibition, "
        "refranation or none (ADR-0082)",
    )
    line: str | None = Field(
        default=None, description="astrocartography_line: asc, dsc, mc or ic (ADR-0086)"
    )
    distance_km: float | None = Field(
        default=None, description="astrocartography_line: distance from the place"
    )

    @classmethod
    def of(cls, s: interpretation.Section, zone: str | None = None) -> SectionOut:
        overlay = s.kind is interpretation.SectionKind.SYNASTRY_OVERLAY
        return cls(
            kind=s.kind,
            title=s.title,
            text=s.text,
            name=None if overlay else s.point,
            point=s.point if overlay else None,
            sign=s.sign,
            house=s.house,
            first=s.first,
            second=s.second,
            aspect=s.aspect,
            orb=s.orb,
            element=s.element,
            modality=s.modality,
            quality=s.quality,
            ruler=s.ruler,
            ruler_house=s.ruler_house,
            transiting=s.transiting,
            natal=s.natal,
            motion=s.motion,
            owner=s.owner,
            time=None if s.jd_ut is None else Instant.of(s.jd_ut, zone),
            dignity=s.dignity,
            sect=s.sect,
            phase=s.phase,
            declination_aspect=s.declination_aspect,
            star=s.star,
            start=instant(s.start_jd, zone),
            end=instant(s.end_jd, zone),
            exact=None if s.exact_jd is None else [Instant.of(t, zone) for t in s.exact_jd],
            retrograde_passes=s.retrograde_passes,
            sub_lord=s.sub_lord,
            level=s.level,
            lot=s.lot,
            angle_from_fortune=s.angle_from_fortune,
            loosing_of_bond=s.loosing_of_bond,
            promissor=s.promissor,
            significator=s.significator,
            direction_motion=s.direction_motion,
            arc=s.arc,
            age=s.age,
            pattern=s.pattern,
            points=None if s.points is None else list(s.points),
            apex=s.apex,
            last_body=s.last_body,
            reception=s.reception,
            antiscia=s.antiscia,
            consideration=s.consideration,
            outcome=s.outcome,
            line=s.line,
            distance_km=s.distance_km,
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
        "summary": "Coordinates, Koch houses, tighter orbs, quincunx, traditional rulers",
        "value": {
            "datetime": "1990-05-15T17:30:00Z",
            "location": {"lat": -23.5505, "lon": -46.6333},
            "house_system": "koch",
            "aspects": ["conjunction", "opposition", "trine", "square", "sextile", "quincunx"],
            "orbs": {"conjunction": 6, "opposition": 6},
            "language": "pt-BR",
            "rulership": "traditional",
        },
    },
    "extras": {
        "summary": "Parallels, asteroids and fixed stars",
        "value": {
            "datetime": "1991-02-27T08:00:00",
            "location": {"city": "Recife", "country": "BR"},
            "declination_aspects": ["parallel", "contraparallel"],
            "asteroids": ["ceres", "pallas", "juno", "vesta"],
            "fixed_stars": True,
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
    """Texts for the chart's factors: element and modality balance, sect, lunar phase,
    Ascendant and Midheaven signs, each planet's sign, house, essential dignities and whether it
    is out of bounds, the north node, Chiron and Lilith, the requested asteroids, the Part of
    Fortune and the Vertex, fixed stars on points (when requested), the twelve house rulers,
    aspects by increasing orb (minor aspects only when requested), then the requested parallels
    and contraparallels, read through the pair's conjunction or tense text, then the aspect
    patterns (ADR-0068). Peregrine planets follow their dignities, and the almuten of the chart
    follows the planets (ADR-0072), then the hyleg and the alcocoden (ADR-0075) and the prenatal
    syzygy (ADR-0078). Mutual
    receptions and antiscia end the reading (ADR-0074).

    New section kinds may be added within /v1: clients should skip kinds they do not know.

    Texts are fixed and original (the same chart always gives the same text) and describe
    tendencies, not predictions.
    """
    response.headers["Cache-Control"] = "no-store"  # birth data (ADR-0022)
    settings = body.with_patterns(body.with_extras(body.chart_settings(body.aspect_config())))
    n = natal(request, body, settings)
    void, void_warnings = natal_void(n.chart, body.void_definition)
    essential = dg.essential_dignities(n.chart, body.dignity_scheme(), n.located.point)
    linked = rc.chart_receptions(n.chart, body.antiscia_orb_or_none())
    giver = hy.find_hyleg(n.chart, essential, body.hyleg_method)
    sections = interpretation.interpret(
        n.chart, interpretation.catalog(body.language), void, essential, linked, giver
    )
    return InterpretationResponse(
        settings=Settings(
            **options_fields(settings),
            **aspect_settings_fields(settings.aspects),
            **natal_extra_settings_fields(settings),
            **pattern_settings_fields(settings),
            language=body.language,
            void_definition=body.void_definition,
            triplicities=body.triplicities,
            terms=body.terms,
            syzygy_degree=body.syzygy_degree,
            antiscia=body.antiscia,
            antiscia_orb=body.antiscia_orb,
            hyleg_method=body.hyleg_method,
        ),
        time=TimeInfo.of(n.resolved, n.chart.jd_ut),
        location=LocationInfo.of(n.located),
        sections=[SectionOut.of(s, n.located.zone) for s in sections],
        warnings=warnings_out((n.resolved,), (*n.chart.warnings, *void_warnings)),
    )
