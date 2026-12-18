"""Primary directions (ADR-0066)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, field_validator

from astroengine import domain
from astroengine.api.v1.common import (
    ChartOptions,
    Instant,
    LocationInfo,
    Natal,
    OptionsOut,
    Subject,
    TimeInfo,
    WarningOut,
    natal,
    options_fields,
    unique,
    warnings_out,
)
from astroengine.domain import AspectType, ChartPoint
from astroengine.domain import directions as pd
from astroengine.engine import Zodiac

router = APIRouter(tags=["primary directions"])

_BIRTH = {"datetime": "1991-02-27T08:00:00", "location": {"city": "Recife", "country": "BR"}}
_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"description": "Invalid request, ambiguous or unknown location, bad date"}
}


class MotionOption(StrEnum):
    DIRECT = "direct"  # default
    CONVERSE = "converse"
    BOTH = "both"


class Promissor(StrEnum):
    SUN = "sun"
    MOON = "moon"
    MERCURY = "mercury"
    VENUS = "venus"
    MARS = "mars"
    JUPITER = "jupiter"
    SATURN = "saturn"
    URANUS = "uranus"
    NEPTUNE = "neptune"
    PLUTO = "pluto"
    NORTH_NODE = "north_node"
    CHIRON = "chiron"
    CERES = "ceres"
    PALLAS = "pallas"
    JUNO = "juno"
    VESTA = "vesta"


class Significator(StrEnum):
    ASCENDANT = "ascendant"
    MC = "mc"
    SUN = "sun"
    MOON = "moon"
    MERCURY = "mercury"
    VENUS = "venus"
    MARS = "mars"
    JUPITER = "jupiter"
    SATURN = "saturn"
    URANUS = "uranus"
    NEPTUNE = "neptune"
    PLUTO = "pluto"
    NORTH_NODE = "north_node"
    CHIRON = "chiron"
    CERES = "ceres"
    PALLAS = "pallas"
    JUNO = "juno"
    VESTA = "vesta"
    PART_OF_FORTUNE = "part_of_fortune"


class MajorAspect(StrEnum):
    CONJUNCTION = "conjunction"
    SEXTILE = "sextile"
    SQUARE = "square"
    TRINE = "trine"
    OPPOSITION = "opposition"


DEFAULT_PROMISSORS = tuple(Promissor)[:10]  # Sun to Pluto
DEFAULT_SIGNIFICATORS = (
    Significator.ASCENDANT,
    Significator.MC,
    Significator.SUN,
    Significator.MOON,
)


class DirectionsRequest(ChartOptions, Subject):
    method: pd.Method = Field(
        default=pd.Method.PLACIDUS, description="placidus (semi-arc, default) or regiomontanus"
    )
    promissor_latitude: pd.PromissorLatitude = Field(
        default=pd.PromissorLatitude.ZERO,
        description="zero (on the ecliptic, default) or body (the body's latitude in its "
        "conjunctions)",
    )
    motion: MotionOption = Field(
        default=MotionOption.DIRECT, description="direct (default), converse or both"
    )
    key: pd.Key = Field(
        default=pd.Key.NAIBOD,
        description="Time key: naibod (0.9856° a year, default) or ptolemy (1° a year)",
    )
    promissors: list[Promissor] | None = Field(
        default=None, description="Points directed; default Sun to Pluto"
    )
    significators: list[Significator] | None = Field(
        default=None, description="Points reached; default ascendant, mc, sun, moon"
    )
    aspects: list[MajorAspect] | None = Field(
        default=None, description="Aspects of the promissor; default the five majors"
    )
    years: float = Field(
        default=pd.DEFAULT_YEARS,
        ge=pd.MIN_YEARS,
        le=pd.MAX_YEARS,
        description="List directions up to this age",
    )

    @field_validator("promissors", "significators", "aspects")
    @classmethod
    def _no_repeats(cls, value: list[Any] | None) -> list[Any] | None:
        if value is not None and not value:
            raise ValueError("give at least one value")
        return unique(value, "values")

    def chosen_promissors(self) -> tuple[ChartPoint, ...]:
        return tuple(ChartPoint(p.value) for p in self.promissors or DEFAULT_PROMISSORS)

    def chosen_significators(self) -> tuple[str, ...]:
        return tuple(s.value for s in self.significators or DEFAULT_SIGNIFICATORS)

    def chosen_aspects(self) -> tuple[AspectType, ...]:
        return tuple(AspectType(a.value) for a in self.aspects or tuple(MajorAspect))

    def motions(self) -> tuple[pd.Motion, ...]:
        if self.motion is MotionOption.BOTH:
            return (pd.Motion.DIRECT, pd.Motion.CONVERSE)
        return (pd.Motion(self.motion.value),)


class DirectionSettings(OptionsOut):
    method: pd.Method
    promissor_latitude: pd.PromissorLatitude
    motion: MotionOption
    key: pd.Key
    promissors: list[ChartPoint]
    significators: list[str]
    aspects: list[AspectType]
    years: float


class DirectionOut(BaseModel):
    promissor: ChartPoint
    aspect: AspectType
    significator: str = Field(description="A chart point or part_of_fortune")
    motion: pd.Motion
    arc: float = Field(description="Degrees of right ascension")
    age: float = Field(description="Years after birth, by the time key")
    time: Instant


class DirectionsResponse(BaseModel):
    settings: DirectionSettings
    time: TimeInfo
    location: LocationInfo
    directions: list[DirectionOut] = Field(description="By arc")
    warnings: list[WarningOut]


EXAMPLES: dict[str, Any] = {
    "placidus": {"summary": "Placidus, Naibod, to the angles and lights", "value": _BIRTH},
    "regiomontanus": {
        "summary": "Regiomontanus, both motions, to the angles only, up to 60 years",
        "value": {
            **_BIRTH,
            "method": "regiomontanus",
            "motion": "both",
            "significators": ["ascendant", "mc"],
            "years": 60,
        },
    },
}


@dataclass(frozen=True, slots=True)
class DirectionsCalc:
    """A directions request resolved and computed, shared with its interpretation."""

    natal: Natal
    settings: domain.ChartSettings  # as requested (echoed)
    directions: tuple[pd.Direction, ...]
    warnings: tuple[domain.ChartWarning, ...]


def calc(request: Request, body: DirectionsRequest) -> DirectionsCalc:
    settings = body.chart_settings()
    wanted = set(body.chosen_promissors()) | {
        ChartPoint(s) for s in body.chosen_significators() if s != pd.PART_OF_FORTUNE
    }
    settings = replace(settings, asteroids=tuple(a for a in domain.ASTEROIDS if a in wanted))
    # Right ascension needs tropical longitudes; directions do not depend on the zodiac.
    n = natal(request, body, replace(settings, zodiac=Zodiac.TROPICAL))
    found, warnings = pd.calc_directions(
        n.chart,
        n.located.point.latitude,
        body.method,
        body.promissor_latitude,
        body.motions(),
        body.key,
        body.chosen_promissors(),
        body.chosen_significators(),
        body.chosen_aspects(),
        body.years,
    )
    return DirectionsCalc(n, settings, found, warnings)


def direction_settings(c: DirectionsCalc, body: DirectionsRequest) -> DirectionSettings:
    return DirectionSettings(
        **options_fields(c.settings),
        method=body.method,
        promissor_latitude=body.promissor_latitude,
        motion=body.motion,
        key=body.key,
        promissors=list(body.chosen_promissors()),
        significators=list(body.chosen_significators()),
        aspects=list(body.chosen_aspects()),
        years=body.years,
    )


@router.post(
    "/directions",
    response_model=DirectionsResponse,
    summary="Primary directions",
    responses=_ERRORS,
)
def directions(
    request: Request,
    response: Response,
    body: Annotated[DirectionsRequest, Body(openapi_examples=EXAMPLES)],
) -> DirectionsResponse:
    """Zodiacal primary directions (Placidus semi-arc or Regiomontanus): each promissor and its
    aspects carried by the diurnal rotation to the significators, as an arc of right ascension
    and an age by the time key (ADR-0066). Sorted by arc, up to `years`."""
    response.headers["Cache-Control"] = "no-store"  # birth data (ADR-0022)
    c = calc(request, body)
    n = c.natal
    zone = n.located.zone
    return DirectionsResponse(
        settings=direction_settings(c, body),
        time=TimeInfo.of(n.resolved, n.chart.jd_ut),
        location=LocationInfo.of(n.located),
        directions=[
            DirectionOut(
                promissor=d.promissor,
                aspect=d.aspect,
                significator=d.significator,
                motion=d.motion,
                arc=d.arc,
                age=d.age,
                time=Instant.of(d.jd, zone),
            )
            for d in c.directions
        ],
        warnings=warnings_out((n.resolved,), (*n.chart.warnings, *c.warnings)),
    )
