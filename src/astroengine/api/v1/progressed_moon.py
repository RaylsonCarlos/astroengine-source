"""Progressed Moon timeline (ADR-0071)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo
from astroengine.api.v1.common import (
    ChartOptions,
    Instant,
    Location,
    Natal,
    OptionsOut,
    Subject,
    WarningOut,
    check_year,
    locate,
    natal,
    options_fields,
    warnings_out,
)
from astroengine.api.v1.synastry import SubjectInfo
from astroengine.domain import progressed_moon as pm
from astroengine.domain import progressions as prog

router = APIRouter(tags=["progressions"])


class TimelineRequest(ChartOptions):
    natal: Subject
    start: dt.datetime = Field(
        description="Start of the period in life; naive = wall-clock time at `location`",
        examples=["2026-01-01T00:00:00"],
    )
    end: dt.datetime = Field(
        description="End of the period; at most 3660 progressed days after `start`",
        examples=["2056-01-01T00:00:00"],
    )
    location: Location | None = Field(
        default=None,
        description="Time zone of naive dates and of the times; default the birth place",
    )
    method: prog.ProgressionMethod = Field(
        default=prog.ProgressionMethod.SECONDARY, description="Not solar_arc"
    )
    events: list[pm.TimelineEvent] | None = Field(
        default=None, min_length=1, description="Events to list; default all"
    )

    @field_validator("start", "end")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @model_validator(mode="after")
    def _a_progression(self) -> Self:
        if self.method is prog.ProgressionMethod.SOLAR_ARC:
            raise ValueError("method 'solar_arc' has no progressed Moon timeline")
        return self

    def selected_events(self) -> tuple[pm.TimelineEvent, ...]:
        chosen = set(self.events or pm.TimelineEvent)
        return tuple(e for e in pm.TimelineEvent if e in chosen)


class TimelineSettings(OptionsOut):
    method: prog.ProgressionMethod
    events: list[pm.TimelineEvent]


class MoonStateOut(BaseModel):
    sign: domain.Sign
    house: int = Field(description="Natal house")
    phase: domain.LunarPhaseName = Field(description="Progressed lunar phase")


class MoonEventOut(BaseModel):
    kind: pm.EventKind
    time: Instant = Field(description="The moment in life")
    progressed_time: float = Field(description="The progressed moment (Julian Day, UT)")
    sign: domain.Sign | None = Field(description="sign_ingress: the sign entered")
    house: int | None = Field(description="house_ingress: the natal house entered")
    phase: domain.LunarPhaseName | None = Field(description="lunar_phase: the phase that starts")

    @classmethod
    def of(cls, e: pm.MoonEvent, zone: str) -> MoonEventOut:
        return cls(
            kind=e.kind,
            time=Instant.of(e.jd_ut, zone),
            progressed_time=e.progressed_jd,
            sign=e.sign,
            house=e.house,
            phase=e.phase,
        )


class TimelineResponse(BaseModel):
    settings: TimelineSettings
    natal: SubjectInfo
    at_start: MoonStateOut = Field(description="The progressed Moon at `start`")
    events: list[MoonEventOut] = Field(description="In time order")
    warnings: list[WarningOut]


@dataclass(frozen=True, slots=True)
class TimelineCalc:
    """A timeline request resolved and run, shared with its interpretation."""

    settings: domain.ChartSettings
    natal: Natal
    zone: str
    times: tuple[geo.ResolvedTime, geo.ResolvedTime]
    events: tuple[pm.TimelineEvent, ...]
    timeline: pm.MoonTimeline

    def settings_fields(self) -> dict[str, Any]:
        return {
            **options_fields(self.settings),
            "method": self.timeline.method,
            "events": list(self.events),
        }

    def warnings_out(self) -> list[WarningOut]:
        n = self.natal
        return warnings_out((n.resolved, *self.times), (*n.chart.warnings, *self.timeline.warnings))


def run_timeline(request: Request, body: TimelineRequest) -> TimelineCalc:
    settings = body.chart_settings()
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    times = (
        geo.resolve_local_time(body.start, located.zone),
        geo.resolve_local_time(body.end, located.zone),
    )
    start, end = (engine.julian_day_ut(t.utc) for t in times)
    events = body.selected_events()
    timeline = pm.progressed_moon_timeline(
        n.chart, n.located.point, start, end, body.method, frozenset(events)
    )
    return TimelineCalc(settings, n, located.zone, times, events, timeline)


EXAMPLES: dict[str, Any] = {
    "secondary": {
        "summary": "Thirty years of the secondary progressed Moon",
        "value": {
            "natal": {
                "datetime": "1991-02-27T08:00:00",
                "location": {"city": "Recife", "country": "BR"},
            },
            "start": "2026-01-01T00:00:00",
            "end": "2056-01-01T00:00:00",
        },
    },
}


@router.post(
    "/progressions/timeline",
    response_model=TimelineResponse,
    summary="Progressed Moon timeline",
)
def timeline(
    request: Request,
    response: Response,
    body: Annotated[TimelineRequest, Body(openapi_examples=EXAMPLES)],
) -> TimelineResponse:
    """When the progressed Moon changes sign, enters each natal house and starts each progressed
    lunar phase in the period, with its state at the start (ADR-0071)."""
    response.headers["Cache-Control"] = "no-store"
    c = run_timeline(request, body)
    s = c.timeline.at_start
    return TimelineResponse(
        settings=TimelineSettings(**c.settings_fields()),
        natal=SubjectInfo.of(c.natal),
        at_start=MoonStateOut(sign=s.sign, house=s.house, phase=s.phase),
        events=[MoonEventOut.of(e, c.zone) for e in c.timeline.events],
        warnings=c.warnings_out(),
    )
