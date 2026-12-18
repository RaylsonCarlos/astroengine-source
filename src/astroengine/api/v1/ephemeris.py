"""Ephemeris over a period (ADR-0039)."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Self

from fastapi import APIRouter, Header, Query, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import domain, engine
from astroengine.api.v1.common import (
    BodyName,
    Instant,
    Strict,
    WarningOut,
    ZodiacPoint,
    cached_json,
    check_year,
    unique,
    utc_moment,
    warnings_out,
)
from astroengine.domain import LilithType, NodeType
from astroengine.domain import ephemeris as eph
from astroengine.engine import Ayanamsa, Zodiac

router = APIRouter(tags=["astronomy"])

STEP_PATTERN = r"^[1-9][0-9]{0,4}[mhd]$"
_UNIT_DAYS = {"m": 1 / 1440, "h": 1 / 24, "d": 1.0}


class EphemerisQuery(Strict):
    start: dt.datetime = Field(description="ISO 8601; naive is UTC", examples=["2027-01-01"])
    end: dt.datetime = Field(description="Not before start; at most 1000 rows")
    step: str = Field(default="1d", pattern=STEP_PATTERN, description="<n>m, <n>h or <n>d")
    bodies: list[BodyName] | None = Field(
        default=None, description="Repeat the parameter; default all chart bodies"
    )
    zodiac: Zodiac = Zodiac.TROPICAL
    ayanamsa: Ayanamsa | None = Field(default=None, description="Sidereal only; default lahiri")
    node: NodeType = NodeType.TRUE
    lilith: LilithType = LilithType.MEAN

    @field_validator("start", "end")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @field_validator("bodies")
    @classmethod
    def _no_repeats(cls, value: list[BodyName] | None) -> list[BodyName] | None:
        return unique(value, "bodies")

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.ayanamsa is not None and self.zodiac is not Zodiac.SIDEREAL:
            raise ValueError("ayanamsa requires zodiac 'sidereal'")
        if utc_moment(self.end) < utc_moment(self.start):
            raise ValueError("end must not be before start")
        return self

    def step_days(self) -> float:
        return int(self.step[:-1]) * _UNIT_DAYS[self.step[-1]]


class EphemerisSettings(BaseModel):
    step: str
    bodies: list[domain.ChartPoint]
    zodiac: Zodiac
    ayanamsa: Ayanamsa | None
    node: NodeType
    lilith: LilithType


class EphemerisBodyOut(BaseModel):
    name: domain.ChartPoint
    longitude: float
    sign: domain.Sign
    degree_in_sign: float
    latitude: float
    distance_au: float
    speed_longitude: float
    retrograde: bool
    declination: float = Field(description="Degrees from the celestial equator (ADR-0063)")


class EphemerisRowOut(BaseModel):
    time: Instant
    bodies: list[EphemerisBodyOut]


class EphemerisResponse(BaseModel):
    settings: EphemerisSettings
    rows: list[EphemerisRowOut]
    warnings: list[WarningOut]


@router.get("/ephemeris", response_model=EphemerisResponse, summary="Ephemeris over a period")
def ephemeris(
    query: Annotated[EphemerisQuery, Query()],
    if_none_match: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Response:
    """Geocentric positions at `start`, `start + step`, … up to `end` (at most 1000 rows)."""
    points = domain.BODY_POINTS if query.bodies is None else tuple(b.point for b in query.bodies)
    settings = domain.ChartSettings(
        zodiac=query.zodiac,
        ayanamsa=query.ayanamsa or Ayanamsa.LAHIRI,
        node=query.node,
        lilith=query.lilith,
    )
    start = engine.julian_day_ut(utc_moment(query.start))
    end = engine.julian_day_ut(utc_moment(query.end))
    rows, warnings = eph.calc_ephemeris(start, end, query.step_days(), points, settings)
    body = EphemerisResponse(
        settings=EphemerisSettings(
            step=query.step,
            bodies=list(points),
            zodiac=query.zodiac,
            ayanamsa=settings.ayanamsa if query.zodiac is Zodiac.SIDEREAL else None,
            node=query.node,
            lilith=query.lilith,
        ),
        rows=[
            EphemerisRowOut(
                time=Instant.of(row.jd_ut, None),
                bodies=[
                    EphemerisBodyOut(
                        name=point,
                        **ZodiacPoint.of(domain.zodiac_position(pos.longitude)).model_dump(),
                        latitude=pos.latitude,
                        distance_au=pos.distance_au,
                        speed_longitude=pos.speed_longitude,
                        retrograde=pos.retrograde,
                        declination=pos.declination,
                    )
                    for point, pos in row.positions
                ],
            )
            for row in rows
        ],
        warnings=warnings_out((), warnings),
    )
    return cached_json(body, if_none_match)
