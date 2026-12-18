"""Transits: snapshot and period search (ADR-0034, ADR-0035)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo
from astroengine.api.v1.common import (
    AspectSettingsOut,
    BodyInNatalOut,
    BodyName,
    ChartOptions,
    FixedStarOut,
    Instant,
    Located,
    Location,
    LocationInfo,
    Natal,
    NatalExtraOptions,
    NatalExtraSettingsOut,
    NatalOut,
    OptionsOut,
    Subject,
    TightAspectOptions,
    TimeInfo,
    WarningOut,
    aspect_settings_fields,
    check_year,
    instant,
    locate,
    moment_at,
    natal,
    natal_extra_settings_fields,
    options_fields,
    unique,
    warnings_out,
)
from astroengine.api.v1.common import LocatedMoment as TransitMoment
from astroengine.domain import AspectType
from astroengine.domain import transits as tr

router = APIRouter(prefix="/transits", tags=["transits"])

_BIRTH = {"datetime": "1991-02-27T08:00:00", "location": {"city": "Recife", "country": "BR"}}


class TransitsRequest(NatalExtraOptions, TightAspectOptions, ChartOptions):
    natal: Subject
    transit: TransitMoment = Field(description="When (and where) to look at the sky")

    def settings(self) -> domain.ChartSettings:
        """Chart settings with the asteroids, stars and declination aspects (ADR-0063)."""
        return self.with_extras(self.chart_settings())


class TransitSettings(NatalExtraSettingsOut, AspectSettingsOut, OptionsOut):
    pass


def transit_settings(
    settings: domain.ChartSettings, config: domain.AspectConfig
) -> TransitSettings:
    return TransitSettings(
        **options_fields(settings),
        **aspect_settings_fields(config),
        **natal_extra_settings_fields(settings),
    )


class TransitAspectOut(BaseModel):
    transiting: domain.ChartPoint
    natal: domain.ChartPoint
    type: AspectType
    aspect_class: domain.AspectClass
    angle: float
    separation: float
    orb: float
    motion: domain.AspectMotion = Field(description="Whether the transiting body nears exact")


class TransitOut(BaseModel):
    time: TimeInfo
    location: LocationInfo
    bodies: list[BodyInNatalOut]
    fixed_stars: list[FixedStarOut] = Field(
        description="Stars conjunct a transiting body; empty unless requested (ADR-0063)"
    )


class TransitDeclinationAspectOut(BaseModel):
    transiting: domain.ChartPoint
    natal: domain.ChartPoint
    type: domain.DeclinationType
    orb: float = Field(description="|d1 - d2| for a parallel, |d1 + d2| for a contraparallel")


class TransitsResponse(BaseModel):
    settings: TransitSettings
    natal: NatalOut
    transit: TransitOut
    aspects: list[TransitAspectOut]
    declination_aspects: list[TransitDeclinationAspectOut] = Field(
        description="Transiting body to natal body; empty unless requested (ADR-0063)"
    )
    warnings: list[WarningOut]


EXAMPLES: dict[str, Any] = {
    "minimal": {
        "summary": "Transits now-ish to a birth chart",
        "value": {"natal": _BIRTH, "transit": {"datetime": "2026-12-12T12:00:00"}},
    },
}


@router.post("", response_model=TransitsResponse, summary="Transits at a moment")
def transits(
    request: Request,
    response: Response,
    body: Annotated[TransitsRequest, Body(openapi_examples=EXAMPLES)],
) -> TransitsResponse:
    """Planets at the transit moment, their natal houses and their aspects to the natal chart.

    Default aspects: the five majors with a 1° orb (ADR-0035).
    """
    response.headers["Cache-Control"] = "no-store"  # birth data (ADR-0022)
    config = body.aspect_config()
    settings = body.settings()
    n = natal(request, body.natal, settings)
    located, resolved, jd = moment_at(request, body.transit, n.located)
    result = tr.calc_transits(n.chart, jd, located.point, config)
    return TransitsResponse(
        settings=transit_settings(settings, config),
        natal=n.out(),
        transit=TransitOut(
            time=TimeInfo.of(resolved, jd),
            location=LocationInfo.of(located),
            bodies=[
                BodyInNatalOut(
                    name=b.point,
                    longitude=b.position.longitude,
                    sign=b.position.sign,
                    degree_in_sign=b.position.degree_in_sign,
                    latitude=b.latitude,
                    distance_au=b.distance_au,
                    speed_longitude=b.speed_longitude,
                    retrograde=b.retrograde,
                    natal_house=b.natal_house,
                )
                for b in result.bodies
            ],
            fixed_stars=[FixedStarOut.of(s) for s in result.fixed_stars],
        ),
        aspects=[transit_aspect(a) for a in result.aspects],
        declination_aspects=[
            TransitDeclinationAspectOut(
                transiting=domain.ChartPoint(a.first),
                natal=domain.ChartPoint(a.second),
                type=a.type,
                orb=a.orb,
            )
            for a in result.declination_aspects
        ],
        warnings=warnings_out((n.resolved, resolved), (*n.chart.warnings, *result.warnings)),
    )


def transit_aspect(a: domain.Aspect) -> TransitAspectOut:
    return TransitAspectOut(
        transiting=domain.ChartPoint(a.first),
        natal=domain.ChartPoint(a.second),
        type=a.type,
        aspect_class=a.type.aspect_class,
        angle=a.type.angle,
        separation=a.separation,
        orb=a.orb,
        motion=a.motion,
    )


# --- search --------------------------------------------------------------------------------


class SearchBase(NatalExtraOptions, ChartOptions):
    """Search fields shared with the search interpretation (ADR-0048)."""

    natal: Subject
    start: dt.datetime = Field(
        description="Naive: wall-clock time at `location` (default the birth place)",
        examples=["2027-01-01T00:00:00"],
    )
    end: dt.datetime = Field(description="After start; at most 3660 days later (400 with the Moon)")
    location: Location | None = Field(
        default=None, description="Time zone of naive start/end and of the local times returned"
    )
    bodies: list[BodyName] | None = Field(
        default=None,
        description="Transiting bodies; default all but the Moon, Lilith and the asteroids",
    )
    aspects: list[AspectType] | None = Field(
        default=None, description="Aspect types; default the five majors"
    )

    @field_validator("start", "end")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @field_validator("bodies", "aspects")
    @classmethod
    def _no_repeats(cls, value: list[Any] | None) -> list[Any] | None:
        return unique(value, "list items")


class SearchRequest(SearchBase):
    events: list[tr.EventKind] | None = Field(
        default=None,
        description="Event types; default aspect, station and ingress. star needs fixed_stars, "
        "parallel and contraparallel need the same type in declination_aspects (ADR-0063)",
    )
    windows: bool = Field(
        default=False,
        description="Also return aspect windows: entering and leaving orb (ADR-0057)",
    )
    window_orb: float = Field(
        default=1.0,
        ge=tr.MIN_WINDOW_ORB,
        le=tr.MAX_WINDOW_ORB,
        description="Orb of the windows in degrees",
    )

    @field_validator("events")
    @classmethod
    def _no_repeated_events(cls, value: list[Any] | None) -> list[Any] | None:
        return unique(value, "list items")

    @model_validator(mode="after")
    def _windows_need_aspects(self) -> Self:
        if self.windows and self.events is not None and tr.EventKind.ASPECT not in self.events:
            raise ValueError("windows require 'aspect' among events")
        events = self.events or ()
        if tr.EventKind.STAR in events and not self.fixed_stars:
            raise ValueError("'star' events require fixed_stars: true")
        for kind, declination in tr.DECLINATION_EVENTS.items():
            if kind in events and declination not in self.declination_aspects:
                raise ValueError(f"'{kind.value}' events require it in declination_aspects")
        return self

    def event_kinds(self) -> tuple[tr.EventKind, ...]:
        return tr.DEFAULT_EVENT_KINDS if self.events is None else tuple(self.events)


@dataclass(frozen=True, slots=True)
class SearchCalc:
    """A search resolved and run, shared with its interpretation (ADR-0048)."""

    settings: domain.ChartSettings
    natal: Natal
    located: Located
    times: tuple[geo.ResolvedTime, geo.ResolvedTime]
    points: tuple[domain.ChartPoint, ...]
    aspects: tuple[AspectType, ...]
    events: tuple[tr.TransitEvent, ...]
    warnings: tuple[domain.ChartWarning, ...]
    windows: tuple[tr.TransitWindow, ...] = ()

    def warnings_out(self) -> list[WarningOut]:
        return warnings_out(
            (self.natal.resolved, *self.times), (*self.natal.chart.warnings, *self.warnings)
        )


def run_search(
    request: Request,
    body: SearchBase,
    kinds: frozenset[tr.EventKind],
    window_orb: float | None = None,
) -> SearchCalc:
    settings = body.with_extras(body.chart_settings())
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    start_time = geo.resolve_local_time(body.start, located.zone)
    end_time = geo.resolve_local_time(body.end, located.zone)
    start = engine.julian_day_ut(start_time.utc)
    end = engine.julian_day_ut(end_time.utc)
    if end <= start:
        raise engine.InvalidDateError("end must be after start")
    points = (
        tr.DEFAULT_SEARCH_POINTS if body.bodies is None else tuple(b.point for b in body.bodies)
    )
    aspects = domain.MAJOR_ASPECTS if body.aspects is None else tuple(body.aspects)
    windows: tuple[tr.TransitWindow, ...] = ()
    if window_orb is None:
        events, warnings = tr.search_transits(
            n.chart, start, end, located.point, points, aspects, kinds
        )
    else:
        events, windows, warnings = tr.search_transit_windows(
            n.chart, start, end, located.point, points, aspects, kinds, window_orb
        )
    return SearchCalc(
        settings, n, located, (start_time, end_time), points, aspects, events, warnings, windows
    )


class SearchSettings(NatalExtraSettingsOut, OptionsOut):
    bodies: list[domain.ChartPoint]
    aspects: list[AspectType]
    events: list[tr.EventKind]
    window_orb: float | None = Field(description="Orb of the windows; null when not requested")


class EventOut(BaseModel):
    type: tr.EventKind
    time: Instant
    body: domain.ChartPoint
    longitude: float
    sign: domain.Sign = Field(description="Sign of the body; for an ingress, the sign entered")
    retrograde: bool
    natal_point: domain.ChartPoint | None = Field(
        default=None, description="aspect, parallel and contraparallel events"
    )
    aspect: AspectType | None = Field(default=None, description="aspect events")
    station: tr.Station | None = Field(default=None, description="station events")
    star: engine.FixedStar | None = Field(default=None, description="star events (ADR-0063)")


class WindowOut(BaseModel):
    body: domain.ChartPoint
    natal_point: domain.ChartPoint
    aspect: AspectType
    start: Instant | None = Field(description="Entering orb; null if already in orb at start")
    end: Instant | None = Field(description="Leaving orb; null if still in orb at end")
    exact: list[Instant] = Field(description="Exact hits inside the window, possibly none")
    retrograde_passes: bool = Field(description="Some exact hit with the body retrograde")


class SearchResponse(BaseModel):
    settings: SearchSettings
    natal: NatalOut
    events: list[EventOut]
    windows: list[WindowOut] = Field(description="Aspect windows; empty unless requested")
    warnings: list[WarningOut]


SEARCH_EXAMPLES: dict[str, Any] = {
    "year": {
        "summary": "One year of exact transits",
        "value": {"natal": _BIRTH, "start": "2027-01-01T00:00:00", "end": "2028-01-01T00:00:00"},
    },
    "windows": {
        "summary": "Slow-planet transits with their windows",
        "value": {
            "natal": _BIRTH,
            "start": "2027-01-01T00:00:00",
            "end": "2029-01-01T00:00:00",
            "bodies": ["jupiter", "saturn", "uranus", "neptune", "pluto"],
            "events": ["aspect"],
            "windows": True,
        },
    },
}


@router.post("/search", response_model=SearchResponse, summary="Transit events over a period")
def search(
    request: Request,
    response: Response,
    body: Annotated[SearchRequest, Body(openapi_examples=SEARCH_EXAMPLES)],
) -> SearchResponse:
    """Exact aspects of transiting bodies to natal points, stations and sign ingresses.

    With `windows`, also the intervals each aspect stays within `window_orb` (ADR-0057).
    A period over the bound answers 422 `range-too-large` (ADR-0035).
    """
    response.headers["Cache-Control"] = "no-store"
    kinds = body.event_kinds()
    c = run_search(request, body, frozenset(kinds), body.window_orb if body.windows else None)
    zone = c.located.zone
    return SearchResponse(
        settings=SearchSettings(
            **options_fields(c.settings),
            **natal_extra_settings_fields(c.settings),
            bodies=list(c.points),
            aspects=list(c.aspects),
            events=list(kinds),
            window_orb=body.window_orb if body.windows else None,
        ),
        natal=c.natal.out(),
        events=[
            EventOut(
                type=e.kind,
                time=Instant.of(e.jd_ut, zone),
                body=e.body,
                longitude=e.longitude,
                sign=e.sign or domain.zodiac_position(e.longitude).sign,
                retrograde=e.retrograde,
                natal_point=e.natal_point,
                aspect=e.aspect,
                station=e.station,
                star=e.star,
            )
            for e in c.events
        ],
        windows=[
            WindowOut(
                body=w.body,
                natal_point=w.natal_point,
                aspect=w.aspect,
                start=instant(w.start, zone),
                end=instant(w.end, zone),
                exact=[Instant.of(t, zone) for t in w.exact],
                retrograde_passes=w.retrograde_passes,
            )
            for w in c.windows
        ],
        warnings=c.warnings_out(),
    )
