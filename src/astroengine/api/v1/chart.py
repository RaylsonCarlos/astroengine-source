"""Natal chart endpoint (ADR-0005, ADR-0007, ADR-0008, ADR-0017, ADR-0018)."""

from __future__ import annotations

import datetime as dt
import re
from datetime import timedelta
from typing import Annotated, Any, Literal, Self

from fastapi import APIRouter, Body, Request, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    field_validator,
    model_validator,
)

from astroengine import domain, engine, geo
from astroengine.api.v1.geo import Candidate
from astroengine.domain import AspectType, LilithType, NodeType, Observer
from astroengine.engine import Ayanamsa, HouseSystem, Zodiac

router = APIRouter(tags=["chart"])

_OFFSET = re.compile(r"^([+-])(\d{2}):(\d{2})(?::(\d{2}))?$")
MAX_ORB = 15.0
# The Moshier fallback covers 3000 BCE - 3000 CE; later dates would need data files we do not ship
# (ADR-0017). Year 0 and BCE dates are not expressible as ISO datetimes.
MAX_YEAR = 2999
MAX_LUMINARY_BONUS = 5.0


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CityLocation(_Strict):
    city: str = Field(min_length=1, max_length=100, description="Exact place name, any accents")
    country: str | None = Field(
        default=None, pattern=r"^[A-Za-z]{2}$", description="ISO 3166-1 alpha-2"
    )
    admin1: str | None = Field(
        default=None, max_length=100, description="State/province: name or GeoNames admin1 code"
    )


class GeonameLocation(_Strict):
    geoname_id: int = Field(description="From /v1/geo/search or an ambiguous-location problem")


class CoordinatesLocation(_Strict):
    lat: float = Field(ge=-90, le=90, description="Latitude, north positive")
    lon: float = Field(ge=-180, le=180, description="Longitude, east positive")
    altitude_m: float = Field(
        default=0.0, ge=-500, le=10000, description="Only used by the topocentric observer"
    )


def _location_kind(value: Any) -> str:
    """Pick the location form by its key, so validation errors name only that form's fields."""
    keys = value.keys() if isinstance(value, dict) else vars(value).keys()
    if "city" in keys:
        return "city"
    if "geoname_id" in keys:
        return "geoname_id"
    return "coordinates"


Location = Annotated[
    Annotated[CityLocation, Tag("city")]
    | Annotated[GeonameLocation, Tag("geoname_id")]
    | Annotated[CoordinatesLocation, Tag("coordinates")],
    Discriminator(_location_kind),
]


class ChartRequest(_Strict):
    datetime: dt.datetime = Field(
        description="Birth time. Without an offset it is local wall-clock time at the place "
        "(ADR-0008); with an offset (e.g. -03:00 or Z) it is used as is.",
        examples=["1990-05-15T14:30:00"],
    )
    utc_offset: str | None = Field(
        default=None,
        description="Explicit UTC offset (±HH:MM or ±HH:MM:SS) for a local datetime; overrides "
        "the place's time zone rules.",
        examples=["-03:00"],
    )
    fold: Literal[0, 1] | None = Field(
        default=None,
        description="For a local time that occurs twice (clocks moved back): 0 = first "
        "occurrence (default), 1 = second.",
    )
    location: Location
    zodiac: Zodiac = Zodiac.TROPICAL
    ayanamsa: Ayanamsa | None = Field(
        default=None, description="Sidereal zodiac only; default lahiri"
    )
    house_system: HouseSystem = HouseSystem.PLACIDUS
    node: NodeType = NodeType.TRUE
    lilith: LilithType = LilithType.MEAN
    observer: Observer = Observer.GEOCENTRIC
    aspects: list[AspectType] | None = Field(
        default=None, description="Aspects to look for; default all major and minor"
    )
    orbs: dict[AspectType, Annotated[float, Field(ge=0, le=MAX_ORB)]] = Field(
        default_factory=dict, description="Per-aspect orb overrides in degrees"
    )
    luminary_orb_bonus: float = Field(
        default=0.0,
        ge=0,
        le=MAX_LUMINARY_BONUS,
        description="Degrees added to the orb of aspects involving the Sun or the Moon",
    )

    @field_validator("datetime")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        if value.year > MAX_YEAR:
            raise ValueError(f"dates after year {MAX_YEAR} are not supported")
        return value

    @field_validator("utc_offset")
    @classmethod
    def _offset_format(cls, value: str | None) -> str | None:
        if value is not None:
            _parse_offset(value)
        return value

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        aware = self.datetime.tzinfo is not None
        if aware and self.utc_offset is not None:
            raise ValueError("give the offset either in datetime or in utc_offset, not both")
        if self.fold is not None and (aware or self.utc_offset is not None):
            raise ValueError("fold only applies to a local time resolved by the place's time zone")
        if self.ayanamsa is not None and self.zodiac is not Zodiac.SIDEREAL:
            raise ValueError("ayanamsa requires zodiac 'sidereal'")
        if self.aspects is not None and len(set(self.aspects)) != len(self.aspects):
            raise ValueError("aspects must not repeat")
        unused = set(self.orbs) - set(AspectType if self.aspects is None else self.aspects)
        if unused:
            raise ValueError(f"orbs given for aspects not requested: {sorted(unused)}")
        return self


def _parse_offset(value: str) -> timedelta:
    m = _OFFSET.match(value)
    if not m:
        raise ValueError("utc_offset must look like +HH:MM or -HH:MM:SS")
    sign, hours, minutes, seconds = m.groups()
    if int(minutes) > 59 or int(seconds or 0) > 59 or int(hours) > 23:
        raise ValueError("utc_offset out of range")
    delta = timedelta(hours=int(hours), minutes=int(minutes), seconds=int(seconds or 0))
    return -delta if sign == "-" else delta


def _fmt_offset(offset: timedelta) -> str:
    sign = "-" if offset < timedelta(0) else "+"
    total = abs(int(offset.total_seconds()))
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{sign}{hours:02d}:{minutes:02d}" + (f":{seconds:02d}" if seconds else "")


# --- response ------------------------------------------------------------------------------


class Settings(BaseModel):
    """Every option that applied, defaults included: resend them to reproduce the chart."""

    zodiac: Zodiac
    ayanamsa: Ayanamsa | None
    house_system: HouseSystem
    node: NodeType
    lilith: LilithType
    observer: Observer
    aspects: list[AspectType]
    orbs: dict[AspectType, float]
    luminary_orb_bonus: float


class TimeInfo(BaseModel):
    local: str = Field(description="Wall-clock time as interpreted, with the offset used")
    utc: str
    utc_offset: str
    timezone: str | None = Field(description="IANA zone used; null with an explicit offset")
    source: geo.TimeSource
    julian_day_ut: float
    tzdb_version: str


class LocationInfo(BaseModel):
    lat: float
    lon: float
    altitude_m: float
    place: Candidate | None = Field(description="The resolved place, for city or geoname_id")


class ZodiacPoint(BaseModel):
    longitude: float = Field(description="Ecliptic longitude, degrees [0, 360)")
    sign: domain.Sign
    degree_in_sign: float = Field(description="Degrees [0, 30)")


class BodyOut(BaseModel):
    name: domain.ChartPoint
    longitude: float = Field(description="Ecliptic longitude, degrees [0, 360)")
    sign: domain.Sign
    degree_in_sign: float = Field(description="Degrees [0, 30)")
    latitude: float
    distance_au: float
    speed_longitude: float = Field(description="Degrees per day; negative when retrograde")
    retrograde: bool
    house: int


class Angles(BaseModel):
    ascendant: ZodiacPoint
    mc: ZodiacPoint
    descendant: ZodiacPoint
    ic: ZodiacPoint


class Cusp(BaseModel):
    house: int
    longitude: float
    sign: domain.Sign
    degree_in_sign: float


class HousesOut(BaseModel):
    system: HouseSystem = Field(description="System used; differs from settings after fallback")
    cusps: list[Cusp]


class AspectOut(BaseModel):
    first: domain.ChartPoint
    second: domain.ChartPoint
    type: AspectType
    aspect_class: domain.AspectClass = Field(description="major or minor (ADR-0005)")
    angle: float = Field(description="Exact angle of the aspect type")
    separation: float = Field(description="Actual angular distance, [0, 180]")
    orb: float = Field(description="|separation - angle|")
    motion: domain.AspectMotion


class WarningOut(BaseModel):
    code: str
    message: str
    offsets: list[str] | None = Field(
        default=None, description="Both UTC offsets in play, for DST warnings"
    )


class ChartResponse(BaseModel):
    settings: Settings
    time: TimeInfo
    location: LocationInfo
    bodies: list[BodyOut]
    angles: Angles
    houses: HousesOut
    aspects: list[AspectOut]
    warnings: list[WarningOut]


# --- endpoint ------------------------------------------------------------------------------

# Request bodies offered by the interactive docs (/docs). Each one must be accepted as is
# (tests/api/test_chart.py runs them all).
CHART_EXAMPLES: dict[str, Any] = {
    "city": {
        "summary": "City name, local time",
        "value": {
            "datetime": "1991-02-27T08:00:00",
            "location": {"city": "Recife", "country": "BR"},
        },
    },
    "options": {
        "summary": "State to disambiguate, explicit offset, chosen aspects and orbs",
        "value": {
            "datetime": "1990-05-15T14:30:00",
            "utc_offset": "-03:00",
            "location": {"city": "Santa Maria", "country": "BR", "admin1": "Rio Grande do Sul"},
            "house_system": "koch",
            "aspects": ["conjunction", "opposition", "trine", "square", "sextile"],
            "orbs": {"conjunction": 8, "opposition": 8},
            "luminary_orb_bonus": 2,
        },
    },
    "coordinates": {
        "summary": "Coordinates, time in UTC",
        "value": {
            "datetime": "1990-05-15T17:30:00Z",
            "location": {"lat": -23.5505, "lon": -46.6333},
        },
    },
    "sidereal": {
        "summary": "Place id from /v1/geo/search, sidereal zodiac",
        "value": {
            "datetime": "1991-02-27T08:00:00",
            "location": {"geoname_id": 3390760},
            "zodiac": "sidereal",
            "ayanamsa": "lahiri",
        },
    },
}


@router.post(
    "/chart",
    response_model=ChartResponse,
    summary="Natal chart",
    responses={422: {"description": "Invalid request, ambiguous or unknown location, bad date"}},
)
def chart(
    request: Request,
    response: Response,
    body: Annotated[ChartRequest, Body(openapi_examples=CHART_EXAMPLES)],
) -> ChartResponse:
    """Positions, angles, houses and aspects for a birth time and place.

    An ambiguous city name answers 422 `ambiguous-location` with `candidates`; retry with a
    `geoname_id` or coordinates (ADR-0007). Ambiguous or nonexistent local times are resolved and
    reported in `warnings`, never rejected (ADR-0008).
    """
    # The response repeats birth data: no cache may keep it (ADR-0022).
    response.headers["Cache-Control"] = "no-store"
    place, point, zone_key = _locate(request, body.location)
    resolved = geo.resolve_local_time(
        body.datetime,
        zone_key,
        utc_offset=_parse_offset(body.utc_offset) if body.utc_offset else None,
        fold=body.fold,
    )
    types = list(AspectType) if body.aspects is None else body.aspects
    orbs = {t: body.orbs.get(t, t.default_orb) for t in types}
    settings = domain.ChartSettings(
        zodiac=body.zodiac,
        ayanamsa=body.ayanamsa or Ayanamsa.LAHIRI,
        house_system=body.house_system,
        node=body.node,
        lilith=body.lilith,
        observer=body.observer,
        aspects=domain.AspectConfig(
            types=tuple(orbs), orbs=orbs, luminary_orb_bonus=body.luminary_orb_bonus
        ),
    )
    result = domain.calc_chart(resolved.utc, point, settings)
    return _response(result, resolved, place, point)


def _locate(request: Request, loc: Location) -> tuple[geo.Place | None, engine.GeoPoint, str]:
    if isinstance(loc, CoordinatesLocation):
        point = engine.GeoPoint(loc.lat, loc.lon, loc.altitude_m)
        return None, point, geo.timezone_at(loc.lat, loc.lon)
    db: geo.PlaceDb = request.app.state.placedb
    if isinstance(loc, GeonameLocation):
        place = db.by_id(loc.geoname_id)
    else:
        place = db.resolve(loc.city, country=loc.country, admin1=loc.admin1)
    # GeoNames has no reliable elevation for every place: sea level (ADR-0017).
    return place, engine.GeoPoint(place.lat, place.lon), place.timezone


def _zp(pos: domain.ZodiacPosition) -> ZodiacPoint:
    return ZodiacPoint(longitude=pos.longitude, sign=pos.sign, degree_in_sign=pos.degree_in_sign)


def _response(
    chart: domain.Chart,
    resolved: geo.ResolvedTime,
    place: geo.Place | None,
    point: engine.GeoPoint,
) -> ChartResponse:
    s = chart.settings
    angles = {a.point.value: _zp(a.position) for a in chart.angles}
    warnings = [
        WarningOut(
            code=w.code, message=w.message, offsets=[_fmt_offset(o) for o in w.offsets] or None
        )
        for w in resolved.warnings
    ] + [WarningOut(code=w.code, message=w.message) for w in chart.warnings]
    return ChartResponse(
        settings=Settings(
            zodiac=s.zodiac,
            ayanamsa=s.ayanamsa if s.zodiac is Zodiac.SIDEREAL else None,
            house_system=s.house_system,
            node=s.node,
            lilith=s.lilith,
            observer=s.observer,
            aspects=list(s.aspects.types),
            orbs={t: s.aspects.orbs[t] for t in s.aspects.types},
            luminary_orb_bonus=s.aspects.luminary_orb_bonus,
        ),
        time=TimeInfo(
            local=resolved.local.isoformat(),
            utc=resolved.utc.isoformat().replace("+00:00", "Z"),
            utc_offset=_fmt_offset(resolved.utc_offset),
            timezone=resolved.timezone,
            source=resolved.source,
            julian_day_ut=chart.jd_ut,
            tzdb_version=geo.TZDB_VERSION,
        ),
        location=LocationInfo(
            lat=point.latitude,
            lon=point.longitude,
            altitude_m=point.altitude_m,
            place=Candidate.of(place) if place else None,
        ),
        bodies=[
            BodyOut(
                name=b.point,
                **_zp(b.position).model_dump(),
                latitude=b.latitude,
                distance_au=b.distance_au,
                speed_longitude=b.speed_longitude,
                retrograde=b.retrograde,
                house=b.house,
            )
            for b in chart.bodies
        ],
        angles=Angles(**angles),
        houses=HousesOut(
            system=chart.houses.system,
            cusps=[
                Cusp(house=i, **_zp(c).model_dump())
                for i, c in enumerate(chart.houses.cusps, start=1)
            ],
        ),
        aspects=[
            AspectOut(
                first=domain.ChartPoint(a.first),
                second=domain.ChartPoint(a.second),
                type=a.type,
                aspect_class=a.type.aspect_class,
                angle=a.type.angle,
                separation=a.separation,
                orb=a.orb,
                motion=a.motion,
            )
            for a in chart.aspects
        ],
        warnings=warnings,
    )
