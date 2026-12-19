"""Interpretation of transits, synastry, composite, progressions and solar returns (ADR-0048).

Each request is the technique's request plus ``language``, with aspects restricted to the five
majors; each calculation is the technique endpoint's own, so both can be shown side by side.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, ClassVar, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo, interpretation
from astroengine.api.v1 import directions as directions_api
from astroengine.api.v1 import lunations as lunations_api
from astroengine.api.v1 import profections as profections_api
from astroengine.api.v1 import progressed_moon as progressed_moon_api
from astroengine.api.v1 import progressions as progressions_api
from astroengine.api.v1 import returns as returns_api
from astroengine.api.v1 import synastry as synastry_api
from astroengine.api.v1 import timelords as timelords_api
from astroengine.api.v1 import transits as transits_api
from astroengine.api.v1.common import (
    MAX_ORB,
    AspectOptions,
    LocationInfo,
    NatalExtraSettingsOut,
    OptionsOut,
    Strict,
    Subject,
    TimeInfo,
    WarningOut,
    locate,
    moment_at,
    natal,
    natal_extra_settings_fields,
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


class TransitSettings(transits_api.TransitSettings):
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
    settings = body.settings()
    n = natal(request, body.natal, settings)
    located, resolved, jd = moment_at(request, body.transit, n.located)
    result = tr.calc_transits(n.chart, jd, located.point, config)
    return TransitsInterpretationResponse(
        settings=TransitSettings(
            **transits_api.transit_settings(settings, config).model_dump(), language=body.language
        ),
        natal=SubjectInfo.of(n),
        transit=SubjectInfo(time=TimeInfo.of(resolved, jd), location=LocationInfo.of(located)),
        sections=_sections(
            interpretation.interpret_transits(result, interpretation.catalog(body.language))
        ),
        warnings=warnings_out((n.resolved, resolved), (*n.chart.warnings, *result.warnings)),
    )


class SearchInterpretationRequest(transits_api.SearchBase, _Language):
    windows: bool = Field(
        default=False,
        description="One section per aspect window instead of per exact hit (ADR-0062)",
    )
    window_orb: float = Field(
        default=1.0,
        ge=tr.MIN_WINDOW_ORB,
        le=tr.MAX_WINDOW_ORB,
        description="Orb of the windows in degrees (ADR-0057)",
    )

    @field_validator("aspects")
    @classmethod
    def _majors(cls, value: list[AspectType] | None) -> list[AspectType] | None:
        _majors_only(tuple(value or ()))
        return value


# The search examples without `events`: this route reads aspect events only.
SEARCH_INTERPRETATION_EXAMPLES: dict[str, Any] = {
    name: {**ex, "value": {k: v for k, v in ex["value"].items() if k != "events"}}
    for name, ex in transits_api.SEARCH_EXAMPLES.items()
}


class SearchSettings(NatalExtraSettingsOut, OptionsOut):
    bodies: list[domain.ChartPoint]
    aspects: list[AspectType]
    window_orb: float | None = Field(
        default=None, description="Orb of the windows; absent when not requested"
    )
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
        SearchInterpretationRequest, Body(openapi_examples=SEARCH_INTERPRETATION_EXAMPLES)
    ],
) -> SearchInterpretationResponse:
    """Texts for the exact aspects of transiting Jupiter to Pluto found over a period, in time
    order, each with its moment. Stations, ingresses and faster bodies have no text.

    With `windows`, one text per aspect window instead (entering and leaving `window_orb`, the
    exact hits inside; ADR-0062), in the order of /v1/transits/search windows.
    The search bounds of /v1/transits/search apply (422 `range-too-large`).
    """
    response.headers["Cache-Control"] = _NO_STORE
    window_orb = body.window_orb if body.windows else None
    kinds = {tr.EventKind.ASPECT}
    if not body.windows:  # declination events are not windowed (ADR-0063)
        kinds |= {k for k, d in tr.DECLINATION_EVENTS.items() if d in body.declination_aspects}
    c = transits_api.run_search(request, body, frozenset(kinds), window_orb)
    catalog = interpretation.catalog(body.language)
    found = (
        interpretation.interpret_transit_windows(c.windows, catalog)
        if body.windows
        else interpretation.interpret_transit_events(c.events, catalog)
    )
    return SearchInterpretationResponse(
        settings=SearchSettings(
            **options_fields(c.settings),
            **natal_extra_settings_fields(c.settings),
            bodies=list(c.points),
            aspects=list(c.aspects),
            window_orb=window_orb,
            language=body.language,
        ),
        natal=SubjectInfo.of(c.natal),
        sections=_sections(found, c.located.zone),
        warnings=c.warnings_out(),
    )


# --- synastry and composite ----------------------------------------------------------------


class SynastryInterpretationRequest(_MajorAspectOptions, synastry_api.SynastryRequest, _Language):
    pass


class PairSettings(synastry_api.PairSettings):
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
    settings = body.settings(config)
    a, b = natal(request, body.first, settings), natal(request, body.second, settings)
    result = syn.calc_synastry(a.chart, b.chart, config)
    return SynastryInterpretationResponse(
        settings=PairSettings(
            **synastry_api.pair_settings_fields(settings, config), language=body.language
        ),
        first=SubjectInfo.of(a),
        second=SubjectInfo.of(b),
        sections=_sections(
            interpretation.interpret_synastry(result, interpretation.catalog(body.language))
        ),
        warnings=warnings_out((a.resolved, b.resolved), (*a.chart.warnings, *b.chart.warnings)),
    )


class CompositeInterpretationRequest(
    _MajorAspectOptions, synastry_api.CompositeBaseRequest, _Language
):
    pass


class CompositeSettings(synastry_api.CompositeBaseSettings):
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
            chart.bodies, chart.angles, chart.aspects, catalog, chart.declination_aspects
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
    settings = body.settings()
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    resolved = geo.resolve_local_time(body.date, located.zone)
    jd = engine.julian_day_ut(resolved.utc)
    angles = body.progressed_angles or prog.ProgressedAngles.SOLAR_ARC
    p = prog.calc_progressions(n.chart, n.located.point, jd, body.method, angles, config)
    return ProgressionsInterpretationResponse(
        settings=ProgressionSettings(
            **progressions_api.progression_settings_fields(settings, config, p),
            language=body.language,
        ),
        natal=SubjectInfo.of(n),
        date=TimeInfo.of(resolved, jd),
        sections=_sections(
            interpretation.interpret_progressions(p, interpretation.catalog(body.language))
        ),
        warnings=warnings_out((n.resolved, resolved), (*n.chart.warnings, *p.warnings)),
    )


class TimelineInterpretationRequest(progressed_moon_api.TimelineRequest, _Language):
    @model_validator(mode="after")
    def _secondary_only(self) -> Self:
        if self.method is not prog.ProgressionMethod.SECONDARY:
            raise ValueError("only method 'secondary' has interpretation texts")
        return self


class TimelineSettings(progressed_moon_api.TimelineSettings):
    language: interpretation.Language


class TimelineInterpretationResponse(_Interpreted):
    settings: TimelineSettings
    natal: SubjectInfo


@router.post(
    "/progressions/timeline",
    response_model=TimelineInterpretationResponse,
    response_model_exclude_none=True,
    summary="Progressed Moon timeline interpretation",
    responses=_ERRORS,
)
def progressed_moon_timeline(
    request: Request,
    response: Response,
    body: Annotated[
        TimelineInterpretationRequest, Body(openapi_examples=progressed_moon_api.EXAMPLES)
    ],
) -> TimelineInterpretationResponse:
    """Texts for the secondary progressed Moon's events in the period, in time order: sign and
    natal-house ingresses and progressed lunar phases (ADR-0071). Other methods answer 422."""
    response.headers["Cache-Control"] = _NO_STORE
    c = progressed_moon_api.run_timeline(request, body)
    catalog = interpretation.catalog(body.language)
    return TimelineInterpretationResponse(
        settings=TimelineSettings(**c.settings_fields(), language=body.language),
        natal=SubjectInfo.of(c.natal),
        sections=_sections(
            interpretation.interpret_progressed_moon_timeline(c.timeline.events, catalog), c.zone
        ),
        warnings=c.warnings_out(),
    )


class ReturnsInterpretationRequest(_MajorAspectOptions, returns_api.ReturnsRequest, _Language):
    @model_validator(mode="after")
    def _texts_exist(self) -> Self:
        if self.body is ret.ReturnBody.MOON:
            raise ValueError("lunar returns and lunar half returns have no interpretation texts")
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
    summary="Solar, planetary and half solar return interpretation",
    responses=_ERRORS,
)
def returns(
    request: Request,
    response: Response,
    body: Annotated[ReturnsInterpretationRequest, Body(openapi_examples=returns_api.EXAMPLES)],
) -> ReturnsInterpretationResponse:
    """Texts for a return. Solar: the return Ascendant's sign, then the return Sun and Moon in
    the return houses. Solar half return: the Sun in its houses. Mercury to Uranus: the returning
    planet in the return houses (ADR-0070). Lunar returns answer 422."""
    response.headers["Cache-Control"] = _NO_STORE
    config = body.aspect_config()
    settings = body.settings(config)
    c = returns_api.calc_return(request, body, settings)
    catalog = interpretation.catalog(body.language)
    bodies = c.chart.bodies
    if body.half:
        found = interpretation.interpret_half_solar_return(bodies, catalog)
    elif body.body is ret.ReturnBody.SUN:
        found = interpretation.interpret_solar_return(bodies, c.chart.angles, catalog)
    else:
        found = interpretation.interpret_planet_return(body.body.point, bodies, catalog)
    return ReturnsInterpretationResponse(
        settings=ReturnSettings(
            **returns_api.return_settings_fields(settings, config, body),
            language=body.language,
        ),
        natal=SubjectInfo.of(c.natal),
        **{
            "return": SubjectInfo(
                time=time_info_at(c.jd_ut, c.located.zone), location=LocationInfo.of(c.located)
            )
        },
        sections=_sections(found),
        warnings=c.warnings(),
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
    month: int = Field(description="The month of the year, 1-12 (ADR-0076)")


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
    """Texts for the year of life `at` falls in: the activated house (whole signs from the
    Ascendant), then the lord of the year; then the house of the month (ADR-0076), with its
    lord named. They describe periods, not events."""
    response.headers["Cache-Control"] = _NO_STORE
    c = profections_api.calc(request, body)
    p = c.profection
    return ProfectionsInterpretationResponse(
        settings=ProfectionsInterpretationSettings(
            **options_fields(c.natal.chart.settings),
            year_start=body.year_start,
            month_start=body.month_start,
            language=body.language,
        ),
        natal=SubjectInfo.of(c.natal),
        age=p.age,
        profected_sign=p.sign,
        house=p.house,
        lord=p.lord,
        month=c.month.number,
        sections=_sections(
            interpretation.interpret_profection(p, interpretation.catalog(body.language), c.month),
            c.located.zone,
        ),
        warnings=warnings_out((c.natal.resolved, c.at), c.natal.chart.warnings),
    )


# --- time lords (ADR-0065) -----------------------------------------------------------------

_AT_REQUIRED = "The moment to interpret; naive = wall-clock time at the birth place"


class FirdariaInterpretationRequest(timelords_api.FirdariaRequest, _Language):
    at: dt.datetime = Field(description=_AT_REQUIRED, examples=["2026-12-12T12:00:00"])


class FirdariaInterpretationSettings(timelords_api.FirdariaSettings):
    language: interpretation.Language


class FirdariaInterpretationResponse(_Interpreted):
    settings: FirdariaInterpretationSettings
    natal: SubjectInfo
    sect: domain.SectName
    current: timelords_api.FirdariaCurrentOut


@router.post(
    "/firdaria",
    response_model=FirdariaInterpretationResponse,
    response_model_exclude_none=True,
    summary="Firdaria interpretation",
    responses=_ERRORS,
)
def firdaria(
    request: Request,
    response: Response,
    body: Annotated[
        FirdariaInterpretationRequest, Body(openapi_examples=timelords_api.FIRDARIA_EXAMPLES)
    ],
) -> FirdariaInterpretationResponse:
    """One text for the firdaria period in force at `at` (`firdaria_period`); the sub-period's
    lord is named in `sub_lord`, with no text of its own. A period of life, not events."""
    response.headers["Cache-Control"] = _NO_STORE
    c = timelords_api.calc_firdaria(request, body)
    assert c.at is not None and c.result.current is not None
    zone = c.natal.located.zone
    lord, sub = c.result.current
    return FirdariaInterpretationResponse(
        settings=FirdariaInterpretationSettings(
            **options_fields(c.natal.chart.settings),
            year_start=body.year_start,
            nocturnal_nodes=body.nocturnal_nodes,
            language=body.language,
        ),
        natal=SubjectInfo.of(c.natal),
        sect=c.result.sect,
        current=timelords_api.FirdariaCurrentOut(lord=lord, sub_lord=sub),
        sections=_sections(
            interpretation.interpret_firdaria(
                c.result, engine.julian_day_ut(c.at.utc), interpretation.catalog(body.language)
            ),
            zone,
        ),
        warnings=warnings_out((c.natal.resolved, c.at), c.natal.chart.warnings),
    )


class ReleasingInterpretationRequest(timelords_api.ReleasingRequest, _Language):
    at: dt.datetime = Field(description=_AT_REQUIRED, examples=["2026-12-12T12:00:00"])


class ReleasingInterpretationSettings(timelords_api.ReleasingSettings):
    language: interpretation.Language


class ReleasingInterpretationResponse(_Interpreted):
    settings: ReleasingInterpretationSettings
    natal: SubjectInfo
    lot: timelords_api.LotPositionOut
    current: list[timelords_api.ReleasingCurrentOut]


@router.post(
    "/releasing",
    response_model=ReleasingInterpretationResponse,
    response_model_exclude_none=True,
    summary="Zodiacal releasing interpretation",
    responses=_ERRORS,
)
def releasing(
    request: Request,
    response: Response,
    body: Annotated[
        ReleasingInterpretationRequest,
        Body(openapi_examples={"spirit": timelords_api.RELEASING_EXAMPLES["spirit"]}),
    ],
) -> ReleasingInterpretationResponse:
    """Texts for the level 1 and level 2 periods in force at `at` (`releasing_period`), one per
    sign; each section names the lot and the level and flags peaks (`angle_from_fortune`) and
    the loosing of the bond. `levels` only widens `current`; deeper levels have no text."""
    response.headers["Cache-Control"] = _NO_STORE
    c = timelords_api.calc_releasing(request, body)
    return ReleasingInterpretationResponse(
        settings=ReleasingInterpretationSettings(
            **timelords_api.releasing_settings(c, body).model_dump(), language=body.language
        ),
        natal=SubjectInfo.of(c.natal),
        lot=timelords_api.lot_out(c, body),
        current=[timelords_api.ReleasingCurrentOut(level=p.level, sign=p.sign) for p in c.current],
        sections=_sections(
            interpretation.interpret_releasing(
                c.current, body.lot, interpretation.catalog(body.language)
            ),
            c.natal.located.zone,
        ),
        warnings=warnings_out(c.times, c.natal.chart.warnings),
    )


# --- primary directions (ADR-0066) ---------------------------------------------------------


class DirectionsInterpretationRequest(directions_api.DirectionsRequest, _Language):
    pass


class DirectionsInterpretationSettings(directions_api.DirectionSettings):
    language: interpretation.Language


class DirectionsInterpretationResponse(_Interpreted):
    settings: DirectionsInterpretationSettings
    natal: SubjectInfo


@router.post(
    "/directions",
    response_model=DirectionsInterpretationResponse,
    response_model_exclude_none=True,
    summary="Primary directions interpretation",
    responses=_ERRORS,
)
def directions(
    request: Request,
    response: Response,
    body: Annotated[
        DirectionsInterpretationRequest, Body(openapi_examples=directions_api.EXAMPLES)
    ],
) -> DirectionsInterpretationResponse:
    """One text per direction of a planet (Sun to Pluto) to the Ascendant or the MC, by arc
    (`direction`, with `time`, `arc` and `age`); other significators have no text. A phase of
    life the direction marks, not an event."""
    response.headers["Cache-Control"] = _NO_STORE
    c = directions_api.calc(request, body)
    return DirectionsInterpretationResponse(
        settings=DirectionsInterpretationSettings(
            **directions_api.direction_settings(c, body).model_dump(), language=body.language
        ),
        natal=SubjectInfo.of(c.natal),
        sections=_sections(
            interpretation.interpret_directions(
                c.directions, interpretation.catalog(body.language)
            ),
            c.natal.located.zone,
        ),
        warnings=warnings_out((c.natal.resolved,), (*c.natal.chart.warnings, *c.warnings)),
    )
