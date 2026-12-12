"""Solar and lunar eclipses (ADR-0040)."""

from __future__ import annotations

import datetime as dt
from enum import StrEnum
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import engine, geo
from astroengine.api.v1.common import (
    Instant,
    LocationInfo,
    PlaceQuery,
    WarningOut,
    cached_json,
    check_year,
    instant,
    locate,
    utc_moment,
    warnings_out,
)
from astroengine.domain import Sign
from astroengine.domain import eclipses as ecl
from astroengine.engine import Ayanamsa, CalcOptions, EclipseType, Zodiac

router = APIRouter(tags=["astronomy"])


class KindFilter(StrEnum):
    ALL = "all"  # default
    SOLAR = "solar"
    LUNAR = "lunar"


class EclipsesQuery(PlaceQuery):
    start: dt.datetime = Field(
        description="ISO 8601; naive is UTC, or wall-clock time at the place when one is given",
        examples=["2027-01-01"],
    )
    end: dt.datetime = Field(description="After start; at most 100 years later")
    kind: KindFilter = KindFilter.ALL
    zodiac: Zodiac = Zodiac.TROPICAL
    ayanamsa: Ayanamsa | None = Field(default=None, description="Sidereal only; default lahiri")

    @field_validator("start", "end")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.ayanamsa is not None and self.zodiac is not Zodiac.SIDEREAL:
            raise ValueError("ayanamsa requires zodiac 'sidereal'")
        return self


class EclipseSettings(BaseModel):
    kind: KindFilter
    zodiac: Zodiac
    ayanamsa: Ayanamsa | None


class SarosOut(BaseModel):
    series: int
    member: int


class SolarPhases(BaseModel):
    begin: Instant | None
    end: Instant | None
    totality_begin: Instant | None = Field(description="Total, annular or hybrid phase")
    totality_end: Instant | None


class LunarPhases(BaseModel):
    penumbral_begin: Instant | None
    partial_begin: Instant | None
    totality_begin: Instant | None
    totality_end: Instant | None
    partial_end: Instant | None
    penumbral_end: Instant | None


class LocalLunarPhases(LunarPhases):
    moonrise: Instant | None = Field(description="If the Moon rises during the eclipse")
    moonset: Instant | None = Field(description="If the Moon sets during the eclipse")


class LocalSolarContacts(BaseModel):
    first_contact: Instant | None
    second_contact: Instant | None
    third_contact: Instant | None
    fourth_contact: Instant | None


class EclipseOut(BaseModel):
    kind: Literal["solar", "lunar"]
    type: EclipseType
    central: bool | None = Field(description="Solar, global only")
    maximum: Instant
    longitude: float = Field(description="Sun (solar) or Moon (lunar) at maximum")
    sign: Sign
    degree_in_sign: float
    saros: SarosOut | None
    magnitude: float = Field(description="Solar: NASA magnitude; lunar: umbral magnitude")
    penumbral_magnitude: float | None = Field(description="Lunar only")
    obscuration: float | None = Field(description="Solar, with a place only")
    altitude: float | None = Field(description="With a place: apparent altitude at maximum")
    visible_at_maximum: bool | None = Field(description="With a place only")
    phases: SolarPhases | LocalSolarContacts | LocalLunarPhases | LunarPhases


class EclipsesResponse(BaseModel):
    settings: EclipseSettings
    location: LocationInfo | None
    eclipses: list[EclipseOut]
    warnings: list[WarningOut]


@router.get("/eclipses", response_model=EclipsesResponse, summary="Solar and lunar eclipses")
def eclipses(
    request: Request,
    query: Annotated[EclipsesQuery, Query()],
    if_none_match: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Response:
    """Eclipses with maximum in the period; with a place, only those visible there, with local
    circumstances (ADR-0040)."""
    loc = query.location()
    located = None if loc is None else locate(request, loc)
    zone = None if located is None else located.zone
    times: tuple[geo.ResolvedTime, ...] = ()
    if located is None:
        start = engine.julian_day_ut(utc_moment(query.start))
        end = engine.julian_day_ut(utc_moment(query.end))
    else:
        times = (
            geo.resolve_local_time(query.start, located.zone),
            geo.resolve_local_time(query.end, located.zone),
        )
        start, end = (engine.julian_day_ut(t.utc) for t in times)
    if end <= start:
        raise engine.InvalidDateError("end must be after start")
    kinds = (
        frozenset(ecl.EclipseKind)
        if query.kind is KindFilter.ALL
        else frozenset({ecl.EclipseKind(query.kind.value)})
    )
    options = CalcOptions(zodiac=query.zodiac, ayanamsa=query.ayanamsa or Ayanamsa.LAHIRI)
    found, warnings = ecl.find_eclipses(
        start, end, kinds, None if located is None else located.point, options
    )
    body = EclipsesResponse(
        settings=EclipseSettings(
            kind=query.kind,
            zodiac=query.zodiac,
            ayanamsa=options.ayanamsa if query.zodiac is Zodiac.SIDEREAL else None,
        ),
        location=None if located is None else LocationInfo.of(located),
        eclipses=[_out(e, zone) for e in found],
        warnings=warnings_out(times, warnings),
    )
    return cached_json(body, if_none_match)


def _out(e: ecl.Eclipse, zone: str | None) -> EclipseOut:
    d = e.details

    def t(value: float | None) -> Instant | None:
        return instant(value, zone)

    phases: SolarPhases | LocalSolarContacts | LocalLunarPhases | LunarPhases
    central = penumbral = obscuration = altitude = visible = None
    if isinstance(d, engine.SolarEclipse):
        central, magnitude = d.central, d.magnitude
        phases = SolarPhases(
            begin=t(d.begin),
            end=t(d.end),
            totality_begin=t(d.totality_begin),
            totality_end=t(d.totality_end),
        )
    elif isinstance(d, engine.LocalSolarEclipse):
        magnitude, obscuration, altitude = d.magnitude, d.obscuration, d.altitude
        visible = d.visible_at_maximum
        phases = LocalSolarContacts(
            first_contact=t(d.first_contact),
            second_contact=t(d.second_contact),
            third_contact=t(d.third_contact),
            fourth_contact=t(d.fourth_contact),
        )
    else:
        magnitude, penumbral = d.umbral_magnitude, d.penumbral_magnitude
        lunar = {
            "penumbral_begin": t(d.penumbral_begin),
            "partial_begin": t(d.partial_begin),
            "totality_begin": t(d.totality_begin),
            "totality_end": t(d.totality_end),
            "partial_end": t(d.partial_end),
            "penumbral_end": t(d.penumbral_end),
        }
        if isinstance(d, engine.LocalLunarEclipse):
            altitude, visible = d.altitude, d.visible_at_maximum
            phases = LocalLunarPhases(**lunar, moonrise=t(d.moonrise), moonset=t(d.moonset))
        else:
            phases = LunarPhases(**lunar)
    return EclipseOut(
        kind=e.kind.value,
        type=d.type,
        central=central,
        maximum=Instant.of(d.maximum, zone),
        longitude=e.luminary.longitude,
        sign=e.luminary.sign,
        degree_in_sign=e.luminary.degree_in_sign,
        saros=None if d.saros is None else SarosOut(series=d.saros.series, member=d.saros.member),
        magnitude=magnitude,
        penumbral_magnitude=penumbral,
        obscuration=obscuration,
        altitude=altitude,
        visible_at_maximum=visible,
        phases=phases,
    )
