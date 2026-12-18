"""New and full moons over a period, optionally in natal houses (ADR-0052)."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Header, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine, geo
from astroengine.api.v1.common import (
    Instant,
    Location,
    Natal,
    Strict,
    Subject,
    WarningOut,
    ZodiacPoint,
    cached_json,
    check_year,
    locate,
    natal,
    unique,
    utc_moment,
    warnings_out,
)
from astroengine.domain import lunations as lun
from astroengine.engine import Ayanamsa, CalcOptions, HouseSystem, Zodiac

router = APIRouter(tags=["lunations"])


class LunationsRequest(Strict):
    start: dt.datetime = Field(
        description="Naive: wall-clock time at `location`, else at the birth place, else UTC",
        examples=["2027-01-01T00:00:00"],
    )
    end: dt.datetime = Field(description="After start; at most 3660 days later")
    phases: list[lun.LunationPhase] | None = Field(
        default=None, description="Default new and full; also first_quarter, last_quarter"
    )
    natal: Subject | None = Field(
        default=None, description="A birth: each lunation then gets its natal house"
    )
    location: Location | None = Field(
        default=None,
        description="Time zone of naive start/end and of the local times returned; default the "
        "birth place",
    )
    zodiac: Zodiac = Zodiac.TROPICAL
    ayanamsa: Ayanamsa | None = Field(
        default=None, description="Sidereal zodiac only; default lahiri"
    )
    house_system: HouseSystem | None = Field(
        default=None, description="Natal houses, only with natal; default placidus"
    )

    @field_validator("start", "end")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @field_validator("phases")
    @classmethod
    def _no_repeats(cls, value: list[Any] | None) -> list[Any] | None:
        return unique(value, "phases")

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.ayanamsa is not None and self.zodiac is not Zodiac.SIDEREAL:
            raise ValueError("ayanamsa requires zodiac 'sidereal'")
        if self.house_system is not None and self.natal is None:
            raise ValueError("house_system only applies with natal")
        return self

    def selected_phases(self) -> tuple[lun.LunationPhase, ...]:
        return lun.DEFAULT_PHASES if self.phases is None else tuple(self.phases)

    def chart_settings(self) -> domain.ChartSettings:
        return domain.ChartSettings(
            zodiac=self.zodiac,
            ayanamsa=self.ayanamsa or Ayanamsa.LAHIRI,
            house_system=self.house_system or HouseSystem.PLACIDUS,
        )


class LunationSettings(BaseModel):
    phases: list[lun.LunationPhase]
    zodiac: Zodiac
    ayanamsa: Ayanamsa | None
    house_system: HouseSystem | None = Field(description="Null without natal")


class LunationOut(BaseModel):
    phase: lun.LunationPhase
    time: Instant
    position: ZodiacPoint = Field(description="The Moon's position at the exact phase")
    natal_house: int | None = Field(default=None, description="Only with natal")
    eclipse: bool = Field(
        description="A solar (new) or lunar (full) eclipse has its maximum within 24 hours; "
        "always false for quarters"
    )


class LunationsResponse(BaseModel):
    settings: LunationSettings
    events: list[LunationOut]
    warnings: list[WarningOut]


@dataclass(frozen=True, slots=True)
class LunationsCalc:
    """A lunation request resolved and run, shared with its interpretation (ADR-0053)."""

    settings: domain.ChartSettings
    natal: Natal | None
    zone: str | None
    times: tuple[geo.ResolvedTime, ...]
    phases: tuple[lun.LunationPhase, ...]
    events: tuple[lun.Lunation, ...]
    warnings: tuple[domain.ChartWarning, ...]

    def warnings_out(self) -> list[WarningOut]:
        resolved = () if self.natal is None else (self.natal.resolved,)
        chart = () if self.natal is None else self.natal.chart.warnings
        return warnings_out((*resolved, *self.times), (*chart, *self.warnings))


def run_lunations(request: Request, body: LunationsRequest) -> LunationsCalc:
    settings = body.chart_settings()
    n = None if body.natal is None else natal(request, body.natal, settings)
    located = locate(request, body.location) if body.location is not None else None
    if located is None and n is not None:
        located = n.located
    times: tuple[geo.ResolvedTime, ...] = ()
    if located is None:
        start = engine.julian_day_ut(utc_moment(body.start))
        end = engine.julian_day_ut(utc_moment(body.end))
    else:
        times = (
            geo.resolve_local_time(body.start, located.zone),
            geo.resolve_local_time(body.end, located.zone),
        )
        start, end = (engine.julian_day_ut(t.utc) for t in times)
    if end <= start:
        raise engine.InvalidDateError("end must be after start")
    cusps = None if n is None else tuple(c.longitude for c in n.chart.houses.cusps)
    options = CalcOptions(zodiac=settings.zodiac, ayanamsa=settings.ayanamsa)
    phases = body.selected_phases()
    events, warnings = lun.find_lunations(start, end, phases, options, cusps)
    zone = None if located is None else located.zone
    return LunationsCalc(settings, n, zone, times, phases, events, warnings)


def lunation_settings(c: LunationsCalc) -> LunationSettings:
    s = c.settings
    return LunationSettings(
        phases=list(c.phases),
        zodiac=s.zodiac,
        ayanamsa=s.ayanamsa if s.zodiac is Zodiac.SIDEREAL else None,
        house_system=None if c.natal is None else s.house_system,
    )


EXAMPLES: dict[str, Any] = {
    "year": {
        "summary": "New and full moons of a year",
        "value": {"start": "2027-01-01T00:00:00Z", "end": "2028-01-01T00:00:00Z"},
    },
    "natal": {
        "summary": "In the natal houses, with the quarters",
        "value": {
            "natal": {
                "datetime": "1991-02-27T08:00:00",
                "location": {"city": "Recife", "country": "BR"},
            },
            "start": "2027-01-01T00:00:00",
            "end": "2027-07-01T00:00:00",
            "phases": ["new", "first_quarter", "full", "last_quarter"],
        },
    },
}


@router.post(
    "/lunations",
    response_model=LunationsResponse,
    summary="New and full moons",
    responses={304: {"description": "Not modified (without natal only)"}},
)
def lunations(
    request: Request,
    body: Annotated[LunationsRequest, Body(openapi_examples=EXAMPLES)],
    if_none_match: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Response:
    """Exact new and full moons (and quarters on request) in the period, to the second, with the
    Moon's sign and, given a birth, the natal house each one falls in (ADR-0052).

    Without a birth the answer is astronomy only and carries an ETag; with one it is `no-store`.
    """
    c = run_lunations(request, body)
    out = LunationsResponse(
        settings=lunation_settings(c),
        events=[
            LunationOut(
                phase=e.phase,
                time=Instant.of(e.jd_ut, c.zone),
                position=ZodiacPoint.of(e.position),
                natal_house=e.natal_house,
                eclipse=e.eclipse,
            )
            for e in c.events
        ],
        warnings=c.warnings_out(),
    )
    if c.natal is not None:  # birth data (ADR-0022)
        return Response(
            out.model_dump_json(),
            media_type="application/json",
            headers={"Cache-Control": "no-store"},
        )
    return cached_json(out, if_none_match)
