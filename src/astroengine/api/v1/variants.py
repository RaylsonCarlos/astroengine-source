"""Heliocentric positions and the draconic chart (ADR-0087)."""

from __future__ import annotations

from typing import Annotated, Any, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field, model_validator

from astroengine import domain, engine
from astroengine.api.v1.chart import NatalRequest, NatalSettings
from astroengine.api.v1.common import (
    AspectOptions,
    AspectOut,
    AspectSettingsOut,
    LocationInfo,
    Subject,
    TimeInfo,
    WarningOut,
    aspect_settings_fields,
    locate,
    natal,
    natal_extra_settings_fields,
    options_fields,
    warnings_out,
)
from astroengine.domain import variants as vr
from astroengine.engine import Ayanamsa, Zodiac

router = APIRouter(tags=["chart"])

BIRTH: dict[str, Any] = {
    "datetime": "1991-02-27T08:00:00",
    "location": {"lat": -8.05, "lon": -34.9},
}


# --- heliocentric ----------------------------------------------------------------------------


class HelioRequest(AspectOptions, Subject):
    zodiac: Zodiac = Zodiac.TROPICAL
    ayanamsa: Ayanamsa | None = Field(
        default=None, description="Sidereal zodiac only; default lahiri"
    )

    @model_validator(mode="after")
    def _ayanamsa_needs_sidereal(self) -> Self:
        if self.ayanamsa is not None and self.zodiac is not Zodiac.SIDEREAL:
            raise ValueError("ayanamsa requires zodiac 'sidereal'")
        return self


class HelioSettings(AspectSettingsOut):
    zodiac: Zodiac
    ayanamsa: Ayanamsa | None


class HelioBodyOut(BaseModel):
    name: vr.HelioPlanet
    longitude: float
    sign: domain.Sign
    degree_in_sign: float
    latitude: float
    distance_au: float = Field(description="Distance from the Sun")
    speed_longitude: float


class HelioAspectOut(BaseModel):
    first: vr.HelioPlanet
    second: vr.HelioPlanet
    type: domain.AspectType
    angle: float
    separation: float
    orb: float
    motion: domain.AspectMotion


class HelioResponse(BaseModel):
    settings: HelioSettings
    time: TimeInfo
    location: LocationInfo
    bodies: list[HelioBodyOut]
    aspects: list[HelioAspectOut]
    warnings: list[WarningOut]


@router.post(
    "/heliocentric", response_model=HelioResponse, summary="Heliocentric positions and aspects"
)
def heliocentric(
    request: Request,
    response: Response,
    body: Annotated[
        HelioRequest, Body(openapi_examples={"birth": {"summary": "A birth", "value": BIRTH}})
    ],
) -> HelioResponse:
    """Mercury to Pluto and the Earth seen from the Sun at the birth instant, with the aspects
    between them; no houses, no Sun, no Moon (ADR-0087). The place gives the time zone."""
    response.headers["Cache-Control"] = "no-store"
    located = locate(request, body.location)
    resolved = body.resolve(located.zone)
    jd = engine.julian_day_ut(resolved.utc)
    ayanamsa = body.ayanamsa or Ayanamsa.LAHIRI
    config = body.aspect_config()
    h = vr.heliocentric(jd, engine.CalcOptions(zodiac=body.zodiac, ayanamsa=ayanamsa), config)
    return HelioResponse(
        settings=HelioSettings(
            **aspect_settings_fields(config),
            zodiac=body.zodiac,
            ayanamsa=ayanamsa if body.zodiac is Zodiac.SIDEREAL else None,
        ),
        time=TimeInfo.of(resolved, jd),
        location=LocationInfo.of(located),
        bodies=[
            HelioBodyOut(
                name=b.planet,
                longitude=b.position.longitude,
                sign=b.position.sign,
                degree_in_sign=b.position.degree_in_sign,
                latitude=b.latitude,
                distance_au=b.distance_au,
                speed_longitude=b.speed_longitude,
            )
            for b in h.bodies
        ],
        aspects=[
            HelioAspectOut(
                first=vr.HelioPlanet(a.first),
                second=vr.HelioPlanet(a.second),
                type=a.type,
                angle=a.type.angle,
                separation=a.separation,
                orb=a.orb,
                motion=a.motion,
            )
            for a in h.aspects
        ],
        warnings=warnings_out((resolved,), h.warnings),
    )


# --- draconic --------------------------------------------------------------------------------


class DraconicRequest(NatalRequest):
    contact_orb: float = Field(
        default=vr.DEFAULT_CONTACT_ORB,
        ge=0.0,
        le=vr.MAX_CONTACT_ORB,
        description="Orb of the draconic-to-natal conjunctions and oppositions",
    )


class DraconicSettings(NatalSettings):
    contact_orb: float


class DraconicPointOut(BaseModel):
    name: str = Field(description="A chart point, a lot or cusp_1 to cusp_12")
    kind: vr.DraconicKind
    longitude: float = Field(description="Draconic longitude: natal minus the north node")
    sign: domain.Sign
    degree_in_sign: float
    natal_longitude: float


class ContactOut(BaseModel):
    draconic: str
    natal: str
    aspect: str = Field(description="conjunction or opposition")
    orb: float


class DraconicResponse(BaseModel):
    settings: DraconicSettings
    time: TimeInfo
    location: LocationInfo
    node_longitude: float = Field(description="Natal longitude of the north node (the shift)")
    points: list[DraconicPointOut]
    aspects: list[AspectOut] = Field(description="The natal aspects: the shift keeps them")
    contacts: list[ContactOut] = Field(description="Draconic points on natal bodies or angles")
    warnings: list[WarningOut]


@router.post("/draconic", response_model=DraconicResponse, summary="Draconic chart")
def draconic(
    request: Request,
    response: Response,
    body: Annotated[
        DraconicRequest, Body(openapi_examples={"birth": {"summary": "A birth", "value": BIRTH}})
    ],
) -> DraconicResponse:
    """The natal chart measured from the north node as 0° Aries: bodies, angles, cusps and
    lots, with the contacts between draconic and natal points (ADR-0087)."""
    response.headers["Cache-Control"] = "no-store"
    settings = body.natal_settings()
    n = natal(request, body, settings)
    d = vr.draconic(n.chart, body.contact_orb)
    return DraconicResponse(
        settings=DraconicSettings(
            **options_fields(settings),
            **aspect_settings_fields(settings.aspects),
            **natal_extra_settings_fields(settings),
            contact_orb=body.contact_orb,
        ),
        time=TimeInfo.of(n.resolved, n.chart.jd_ut),
        location=LocationInfo.of(n.located),
        node_longitude=d.node_longitude,
        points=[
            DraconicPointOut(
                name=p.name,
                kind=p.kind,
                longitude=p.position.longitude,
                sign=p.position.sign,
                degree_in_sign=p.position.degree_in_sign,
                natal_longitude=p.natal_longitude,
            )
            for p in d.points
        ],
        aspects=[AspectOut.of(a) for a in n.chart.aspects],
        contacts=[
            ContactOut(draconic=c.draconic, natal=c.natal, aspect=c.aspect, orb=c.orb)
            for c in d.contacts
        ],
        warnings=warnings_out((n.resolved,), n.chart.warnings),
    )
