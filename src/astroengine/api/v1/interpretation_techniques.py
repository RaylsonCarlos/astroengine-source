"""Interpretation of transits, synastry, composite, progressions and solar returns (ADR-0048).

Each request is the technique's request plus ``language``, with aspects restricted to the five
majors; each calculation is the technique endpoint's own, so both can be shown side by side.
"""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo, interpretation
from astroengine.api.v1 import lunations as lunations_api
from astroengine.api.v1 import profections as profections_api
from astroengine.api.v1 import progressions as progressions_api
from astroengine.api.v1 import returns as returns_api
from astroengine.api.v1 import synastry as synastry_api
from astroengine.api.v1 import transits as transits_api
from astroengine.api.v1.common import (
    MAX_ORB,
    AspectOptions,
    AspectSettingsOut,
    DeclinationSettingsOut,
    LocationInfo,
    OptionsOut,
    Strict,
    Subject,
    TimeInfo,
    WarningOut,
    aspect_settings_fields,
    declination_settings_fields,
    locate,
    moment_at,
    natal,
    options_fields,
    time_info_at,
    warnings_out,
)
from astroengine.api.v1.interpretation import SectionOut
from astroengine.api.v1.synastry import SubjectInfo
from astroengine.domain import AspectType
from astroengine.domain import lunations as lun
from astroengine.domain import progressions as prog
from astroengine.domain import returns as ret
from astroengine.domain import synastry as syn
from astroengine.domain import transits as tr

router = APIRouter(prefix="/interpretation", tags=["interpretation"])

_NO_STORE = "no-store"  # birth data (ADR-0022)
_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"description": "Invalid request, ambiguous or unknown location, bad date"}
}


def _majors_only(aspects: tuple[AspectType, ...]) -> None:
    minor = [a.value for a in aspects if a not in domain.MAJOR_ASPECTS]
    if minor:
        raise ValueError(f"only major aspects have interpretation texts: {minor}")


class _Language(Strict):
    language: interpretation.Language = Field(
        default=interpretation.Language.PT_BR, description="Language of the texts"
    )


class _MajorsOnly(AspectOptions):
    """Rejects minor aspects: the catalog has texts for the five majors only (ADR-0048)."""

    @model_validator(mode="after")
    def _majors(self) -> Self:
        _majors_only(self.selected_aspects())
        return self


class _MajorAspectOptions(_MajorsOnly):
    """Synastry, composite, returns: the five majors with natal orbs (ADR-0006)."""

    DEFAULT_ASPECTS: ClassVar[tuple[AspectType, ...]] = domain.MAJOR_ASPECTS

    aspects: list[AspectType] | None = Field(
        default=None, description="Major aspects to look for; default all five"
    )
    orbs: dict[AspectType, Annotated[float, Field(ge=0, le=MAX_ORB)]] = Field(
        default_factory=dict, description="Per-aspect orb overrides in degrees; default natal"
    )


class _Interpreted(BaseModel):
    sections: list[SectionOut]
    warnings: list[WarningOut]


def _sections(found: tuple[interpretation.Section, ...], zone: str | None = None) -> Any:
    return [SectionOut.of(s, zone) for s in found]


# --- transits ------------------------------------------------------------------------------


class TransitsInterpretationRequest(_MajorsOnly, transits_api.TransitsRequest, _Language):
    pass


class TransitSettings(AspectSettingsOut, OptionsOut):
    language: interpretation.Language


class TransitsInterpretationResponse(_Interpreted):
    settings: TransitSettings
    natal: SubjectInfo
    transit: SubjectInfo


@router.post(
    "/transits",
    response_model=TransitsInterpretationResponse,
    response_model_exclude_none=True,
    summary="Transit interpretation",
    responses=_ERRORS,
)
def transits(
    request: Request,
    response: Response,
    body: Annotated[TransitsInterpretationRequest, Body(openapi_examples=transits_api.EXAMPLES)],
) -> TransitsInterpretationResponse:
    """Texts for transiting Jupiter to Pluto: the natal house each one crosses, then their
    aspects to the natal planets, Ascendant and Midheaven by increasing orb.

    Faster bodies are computed (as in /v1/transits) but get no text. Texts describe a period,
    not an event. Clients should skip section kinds they do not know.
    """
    response.headers["Cache-Control"] = _NO_STORE
    config = body.aspect_config()
    settings = body.chart_settings()
    n = natal(request, body.natal, settings)
    located, resolved, jd = moment_at(request, body.transit, n.located)
    result = tr.calc_transits(n.chart, jd, located.point, config)
    return TransitsInterpretationResponse(
        settings=TransitSettings(
            **options_fields(settings), **aspect_settings_fields(config), language=body.language
        ),
        natal=SubjectInfo.of(n),
        transit=SubjectInfo(time=TimeInfo.of(resolved, jd), location=LocationInfo.of(located)),
        sections=_sections(
            interpretation.interpret_transits(result, interpretation.catalog(body.language))
        ),
        warnings=warnings_out((n.resolved, resolved), (*n.chart.warnings, *result.warnings)),
    )


class SearchInterpretationRequest(transits_api.SearchBase, _Language):
    @field_validator("aspects")
    @classmethod
    def _majors(cls, value: list[AspectType] | None) -> list[AspectType] | None:
        _majors_only(tuple(value or ()))
        return value


class SearchSettings(OptionsOut):
    bodies: list[domain.ChartPoint]
    aspects: list[AspectType]
    language: interpretation.Language


class SearchInterpretationResponse(_Interpreted):
    settings: SearchSettings
    natal: SubjectInfo


@router.post(
    "/transits/search",
    response_model=SearchInterpretationResponse,
    response_model_exclude_none=True,
    summary="Transit search interpretation",
    responses=_ERRORS,
)
def transit_search(
    request: Request,
    response: Response,
    body: Annotated[
        SearchInterpretationRequest, Body(openapi_examples=transits_api.SEARCH_EXAMPLES)
    ],
) -> SearchInterpretationResponse:
    """Texts for the exact aspects of transiting Jupiter to Pluto found over a period, in time
    order, each with its moment. Stations, ingresses and faster bodies have no text.

    The search bounds of /v1/transits/search apply (422 `range-too-large`).
    """
    response.headers["Cache-Control"] = _NO_STORE
    c = transits_api.run_search(request, body, frozenset({tr.EventKind.ASPECT}))
    return SearchInterpretationResponse(
        settings=SearchSettings(
            **options_fields(c.settings),
            bodies=list(c.points),
            aspects=list(c.aspects),
            language=body.language,
        ),
        natal=SubjectInfo.of(c.natal),
        sections=_sections(
            interpretation.interpret_transit_events(
                c.events, interpretation.catalog(body.language)
            ),
            c.located.zone,
        ),
        warnings=c.warnings_out(),
    )


# --- synastry and composite ----------------------------------------------------------------


class SynastryInterpretationRequest(_MajorAspectOptions, synastry_api.SynastryRequest, _Language):
    pass


class PairSettings(DeclinationSettingsOut, AspectSettingsOut, OptionsOut):
    language: interpretation.Language


class SynastryInterpretationResponse(_Interpreted):
    settings: PairSettings
    first: SubjectInfo
    second: SubjectInfo


@router.post(
    "/synastry",
    response_model=SynastryInterpretationResponse,
    response_model_exclude_none=True,
    summary="Synastry interpretation",
    responses=_ERRORS,
)
def synastry(
    request: Request,
    response: Response,
    body: Annotated[
        SynastryInterpretationRequest,
        Body(openapi_examples={"pair": {"summary": "Two births", "value": synastry_api.PAIR}}),
    ],
) -> SynastryInterpretationResponse:
    """Texts for the aspects between the two charts (planets, Ascendant and Midheaven) by
    increasing orb, then each person's planets in the other's houses: first in second, then
    second in first. Requested parallels and contraparallels between planets come after the
    aspects, read through the pair's conjunction or tense text (ADR-0059). Texts fit any kind of
    relationship."""
    response.headers["Cache-Control"] = _NO_STORE
    config = body.aspect_config()
    settings = body.with_declinations(body.chart_settings(config))
    a, b = natal(request, body.first, settings), natal(request, body.second, settings)
    result = syn.calc_synastry(a.chart, b.chart, config)
    return SynastryInterpretationResponse(
        settings=PairSettings(
            **options_fields(settings),
            **aspect_settings_fields(config),
            **declination_settings_fields(settings),
            language=body.language,
        ),
        first=SubjectInfo.of(a),
        second=SubjectInfo.of(b),
        sections=_sections(
            interpretation.interpret_synastry(result, interpretation.catalog(body.language))
        ),
        warnings=warnings_out((a.resolved, b.resolved), (*a.chart.warnings, *b.chart.warnings)),
    )


class CompositeInterpretationRequest(_MajorAspectOptions, synastry_api.CompositeRequest, _Language):
    pass


class CompositeSettings(synastry_api.CompositeSettings):
    language: interpretation.Language


class CompositeInterpretationResponse(_Interpreted):
    settings: CompositeSettings
    first: SubjectInfo
    second: SubjectInfo
    davison: SubjectInfo | None = Field(
        default=None, description="Davison method: the mean moment and the midpoint place"
    )


@router.post(
    "/composite",
    response_model=CompositeInterpretationResponse,
    response_model_exclude_none=True,
    summary="Composite chart interpretation",
    responses=_ERRORS,
)
def composite(
    request: Request,
    response: Response,
    body: Annotated[
        CompositeInterpretationRequest,
        Body(openapi_examples=synastry_api.COMPOSITE_EXAMPLES),
    ],
) -> CompositeInterpretationResponse:
    """Texts for the composite chart (midpoint by default, or Davison): Ascendant and
    Midheaven signs, each planet's sign and house, aspects between planets by increasing orb."""
    response.headers["Cache-Control"] = _NO_STORE
    c = synastry_api.calc_composite(request, body)
    catalog = interpretation.catalog(body.language)
    davison: SubjectInfo | None = None
    if c.midpoint is not None:
        found = interpretation.interpret_composite(
            c.midpoint.bodies, c.midpoint.angles, c.midpoint.aspects, catalog
        )
    else:
        assert c.davison is not None and c.davison_place is not None
        jd, chart = c.davison
        found = interpretation.interpret_composite(
            chart.bodies, chart.angles, chart.aspects, catalog
        )
        davison = SubjectInfo(
            time=time_info_at(jd, c.davison_place.zone),
            location=LocationInfo.of(c.davison_place),
        )
    return CompositeInterpretationResponse(
        settings=CompositeSettings(**c.settings_out().model_dump(), language=body.language),
        first=SubjectInfo.of(c.first),
        second=SubjectInfo.of(c.second),
        davison=davison,
        sections=_sections(found),
        warnings=c.warnings(),
    )


# --- progressions and returns --------------------------------------------------------------


class ProgressionsInterpretationRequest(
    _MajorsOnly, progressions_api.ProgressionsRequest, _Language
):
    @model_validator(mode="after")
    def _secondary_only(self) -> Self:
        if self.method is not prog.ProgressionMethod.SECONDARY:
            raise ValueError("only method 'secondary' has interpretation texts")
        return self


class ProgressionSettings(progressions_api.ProgressionSettings):
    language: interpretation.Language


class ProgressionsInterpretationResponse(_Interpreted):
    settings: ProgressionSettings
    natal: SubjectInfo
    date: TimeInfo = Field(description="The moment in life progressed to")


@router.post(
    "/progressions",
    response_model=ProgressionsInterpretationResponse,
    response_model_exclude_none=True,
    summary="Secondary progression interpretation",
    responses=_ERRORS,
)
def progressions(
    request: Request,
    response: Response,
    body: Annotated[
        ProgressionsInterpretationRequest, Body(openapi_examples=progressions_api.EXAMPLES)
    ],
) -> ProgressionsInterpretationResponse:
    """Texts for secondary progressions: the progressed Moon's sign and natal house, then the
    progressed Sun's sign. Other methods answer 422."""
    response.headers["Cache-Control"] = _NO_STORE
    config = body.aspect_config()
    settings = body.chart_settings()
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    resolved = geo.resolve_local_time(body.date, located.zone)
    jd = engine.julian_day_ut(resolved.utc)
    angles = body.progressed_angles or prog.ProgressedAngles.SOLAR_ARC
    p = prog.calc_progressions(n.chart, n.located.point, jd, body.method, angles, config)
    return ProgressionsInterpretationResponse(
        settings=ProgressionSettings(
            **options_fields(settings),
            **aspect_settings_fields(config),
            method=body.method,
            progressed_angles=p.angles_method,
            language=body.language,
        ),
        natal=SubjectInfo.of(n),
        date=TimeInfo.of(resolved, jd),
        sections=_sections(
            interpretation.interpret_progressions(p, interpretation.catalog(body.language))
        ),
        warnings=warnings_out((n.resolved, resolved), (*n.chart.warnings, *p.warnings)),
    )


class ReturnsInterpretationRequest(_MajorAspectOptions, returns_api.ReturnsRequest, _Language):
    @model_validator(mode="after")
    def _solar_only(self) -> Self:
        if self.body is not ret.ReturnBody.SUN:
            raise ValueError("only body 'sun' (solar return) has interpretation texts")
        return self


class ReturnSettings(returns_api.ReturnSettings):
    language: interpretation.Language


class ReturnsInterpretationResponse(_Interpreted):
    settings: ReturnSettings
    natal: SubjectInfo
    return_: SubjectInfo = Field(alias="return", serialization_alias="return")


@router.post(
    "/returns",
    response_model=ReturnsInterpretationResponse,
    response_model_exclude_none=True,
    response_model_by_alias=True,
    summary="Solar return interpretation",
    responses=_ERRORS,
)
def returns(
    request: Request,
    response: Response,
    body: Annotated[ReturnsInterpretationRequest, Body(openapi_examples=returns_api.EXAMPLES)],
) -> ReturnsInterpretationResponse:
    """Texts for the solar return: the return Ascendant's sign, then the return Sun and Moon in
    the return houses. Lunar returns answer 422."""
    response.headers["Cache-Control"] = _NO_STORE
    config = body.aspect_config()
    settings = body.chart_settings(config)
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    after = geo.resolve_local_time(body.after, located.zone)
    jd = ret.find_return(n.chart, body.body, engine.julian_day_ut(after.utc), located.point)
    chart = domain.calc_chart_jd(jd, located.point, settings)
    return ReturnsInterpretationResponse(
        settings=ReturnSettings(
            **options_fields(settings),
            **aspect_settings_fields(config),
            body=body.body,
            language=body.language,
        ),
        natal=SubjectInfo.of(n),
        **{
            "return": SubjectInfo(
                time=time_info_at(jd, located.zone), location=LocationInfo.of(located)
            )
        },
        sections=_sections(
            interpretation.interpret_solar_return(
                chart.bodies, chart.angles, interpretation.catalog(body.language)
            )
        ),
        warnings=warnings_out((n.resolved, after), (*n.chart.warnings, *chart.warnings)),
    )


# --- lunations (ADR-0053) ------------------------------------------------------------------

_TEXT_PHASES = (lun.LunationPhase.NEW, lun.LunationPhase.FULL)


class LunationsInterpretationRequest(lunations_api.LunationsRequest, _Language):
    """The /v1/lunations request with a birth required and new and full moons only."""

    natal: Subject = Field(description="The birth: each lunation is read in its natal house")
    phases: list[lun.LunationPhase] | None = Field(
        default=None, description="new and full (default both); quarters have no text"
    )

    @field_validator("phases")
    @classmethod
    def _text_phases(cls, value: list[lun.LunationPhase] | None) -> list[lun.LunationPhase] | None:
        other = [p.value for p in value or () if p not in _TEXT_PHASES]
        if other:
            raise ValueError(f"only new and full moons have interpretation texts: {other}")
        return value


class LunationsInterpretationSettings(lunations_api.LunationSettings):
    language: interpretation.Language


class LunationsInterpretationResponse(_Interpreted):
    settings: LunationsInterpretationSettings
    natal: SubjectInfo


_LUNATION_EXAMPLES: dict[str, Any] = {
    "year": {
        "summary": "New and full moons of a year in the natal houses",
        "value": {
            "natal": {
                "datetime": "1991-02-27T08:00:00",
                "location": {"city": "Recife", "country": "BR"},
            },
            "start": "2027-01-01T00:00:00",
            "end": "2028-01-01T00:00:00",
        },
    },
}


@router.post(
    "/lunations",
    response_model=LunationsInterpretationResponse,
    response_model_exclude_none=True,
    summary="Lunation interpretation",
    responses=_ERRORS,
)
def lunations(
    request: Request,
    response: Response,
    body: Annotated[LunationsInterpretationRequest, Body(openapi_examples=_LUNATION_EXAMPLES)],
) -> LunationsInterpretationResponse:
    """One text per new or full moon in the period, in time order, for the natal house it falls
    in; the title names its sign. Each text describes the cycle of about four weeks it opens or
    lights up, not an event. The bounds of /v1/lunations apply (422 `range-too-large`)."""
    response.headers["Cache-Control"] = _NO_STORE
    c = lunations_api.run_lunations(request, body)
    assert c.natal is not None
    return LunationsInterpretationResponse(
        settings=LunationsInterpretationSettings(
            **lunations_api.lunation_settings(c).model_dump(), language=body.language
        ),
        natal=SubjectInfo.of(c.natal),
        sections=_sections(
            interpretation.interpret_lunations(c.events, interpretation.catalog(body.language)),
            c.zone,
        ),
        warnings=c.warnings_out(),
    )


# --- profections (ADR-0058) ----------------------------------------------------------------


class ProfectionsInterpretationRequest(profections_api.ProfectionsRequest, _Language):
    pass


class ProfectionsInterpretationSettings(profections_api.ProfectionSettings):
    language: interpretation.Language


class ProfectionsInterpretationResponse(_Interpreted):
    settings: ProfectionsInterpretationSettings
    natal: SubjectInfo
    age: int = Field(description="Completed years of life at `at`")
    profected_sign: domain.Sign
    house: int
    lord: domain.ChartPoint


@router.post(
    "/profections",
    response_model=ProfectionsInterpretationResponse,
    response_model_exclude_none=True,
    summary="Profection interpretation",
    responses=_ERRORS,
)
def profections(
    request: Request,
    response: Response,
    body: Annotated[
        ProfectionsInterpretationRequest, Body(openapi_examples=profections_api.EXAMPLES)
    ],
) -> ProfectionsInterpretationResponse:
    """Two texts for the year of life `at` falls in: the activated house (whole signs from the
    Ascendant), then the lord of the year. Both describe the year as a period, not events."""
    response.headers["Cache-Control"] = _NO_STORE
    c = profections_api.calc(request, body)
    p = c.profection
    return ProfectionsInterpretationResponse(
        settings=ProfectionsInterpretationSettings(
            **options_fields(c.natal.chart.settings),
            year_start=body.year_start,
            language=body.language,
        ),
        natal=SubjectInfo.of(c.natal),
        age=p.age,
        profected_sign=p.sign,
        house=p.house,
        lord=p.lord,
        sections=_sections(
            interpretation.interpret_profection(p, interpretation.catalog(body.language))
        ),
        warnings=warnings_out((c.natal.resolved, c.at), c.natal.chart.warnings),
    )
