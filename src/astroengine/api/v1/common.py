"""Request and response pieces shared by the /v1 endpoints (ADR-0017, ADR-0033)."""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass, replace
from datetime import UTC, timedelta
from enum import StrEnum
from typing import Annotated, Any, ClassVar, Literal, Self

from fastapi import Request, Response
from pydantic import (
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    Tag,
    field_validator,
    model_validator,
)

from astroengine import domain, engine, geo, metrics
from astroengine.api.v1.geo import Candidate
from astroengine.domain import AspectType, LilithType, NodeType, Observer
from astroengine.domain import dignities as dg
from astroengine.domain import hyleg as hy
from astroengine.domain import lunations as lun
from astroengine.domain import receptions as rc
from astroengine.domain import void_of_course as vc
from astroengine.engine import Ayanamsa, HouseSystem, Zodiac

_OFFSET = re.compile(r"^([+-])(\d{2}):(\d{2})(?::(\d{2}))?$")
MAX_ORB = 15.0
# The Moshier fallback covers 3000 BCE - 3000 CE; later dates would need data files we do not ship
# (ADR-0017). Year 0 and BCE dates are not expressible as ISO datetimes.
MAX_YEAR = 2999
MAX_LUMINARY_BONUS = 5.0
# Not personal and deterministic for a given image: a day bounds staleness (ADR-0022, ADR-0039).
ASTRONOMY_CACHE_CONTROL = "private, max-age=86400"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- locations -----------------------------------------------------------------------------


class CityLocation(Strict):
    city: str = Field(min_length=1, max_length=100, description="Exact place name, any accents")
    country: str | None = Field(
        default=None, pattern=r"^[A-Za-z]{2}$", description="ISO 3166-1 alpha-2"
    )
    admin1: str | None = Field(
        default=None, max_length=100, description="State/province: name or GeoNames admin1 code"
    )


class GeonameLocation(Strict):
    geoname_id: int = Field(description="From /v1/geo/search or an ambiguous-location problem")


class CoordinatesLocation(Strict):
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


class PlaceQuery(Strict):
    """A place in query parameters (GET endpoints): one of the three location forms."""

    lat: float | None = Field(default=None, ge=-90, le=90, description="With lon")
    lon: float | None = Field(default=None, ge=-180, le=180, description="With lat")
    altitude_m: float | None = Field(default=None, ge=-500, le=10000, description="With lat/lon")
    geoname_id: int | None = None
    city: str | None = Field(default=None, min_length=1, max_length=100)
    country: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$", description="With city")
    admin1: str | None = Field(default=None, max_length=100, description="With city")

    @model_validator(mode="after")
    def _one_form(self) -> Self:
        forms = [
            self.city is not None,
            self.geoname_id is not None,
            self.lat is not None or self.lon is not None,
        ]
        if sum(forms) > 1:
            raise ValueError("give the place as city, geoname_id or lat/lon, not several")
        if (self.lat is None) != (self.lon is None):
            raise ValueError("lat and lon go together")
        if self.city is None and (self.country is not None or self.admin1 is not None):
            raise ValueError("country and admin1 only refine a city")
        if self.lat is None and self.altitude_m is not None:
            raise ValueError("altitude_m only applies to lat/lon")
        return self

    def location(self) -> CityLocation | GeonameLocation | CoordinatesLocation | None:
        if self.city is not None:
            return CityLocation(city=self.city, country=self.country, admin1=self.admin1)
        if self.geoname_id is not None:
            return GeonameLocation(geoname_id=self.geoname_id)
        if self.lat is not None and self.lon is not None:
            return CoordinatesLocation(lat=self.lat, lon=self.lon, altitude_m=self.altitude_m or 0)
        return None


@dataclass(frozen=True, slots=True)
class Located:
    place: geo.Place | None
    point: engine.GeoPoint
    zone: str  # IANA zone of the point


def locate(request: Request, loc: CityLocation | GeonameLocation | CoordinatesLocation) -> Located:
    if isinstance(loc, CoordinatesLocation):
        point = engine.GeoPoint(loc.lat, loc.lon, loc.altitude_m)
        return Located(None, point, geo.timezone_at(loc.lat, loc.lon))
    db: geo.PlaceDb = request.app.state.placedb
    if isinstance(loc, GeonameLocation):
        place = db.by_id(loc.geoname_id)
    else:
        place = db.resolve(loc.city, country=loc.country, admin1=loc.admin1)
    # GeoNames has no reliable elevation for every place: sea level (ADR-0017).
    return Located(place, engine.GeoPoint(place.lat, place.lon), place.timezone)


def located_at(point: engine.GeoPoint) -> Located:
    """A computed point (Davison midpoint) with its time zone."""
    return Located(None, point, geo.timezone_at(point.latitude, point.longitude))


# --- moments -------------------------------------------------------------------------------


def parse_offset(value: str) -> timedelta:
    m = _OFFSET.match(value)
    if not m:
        raise ValueError("utc_offset must look like +HH:MM or -HH:MM:SS")
    sign, hours, minutes, seconds = m.groups()
    if int(minutes) > 59 or int(seconds or 0) > 59 or int(hours) > 23:
        raise ValueError("utc_offset out of range")
    delta = timedelta(hours=int(hours), minutes=int(minutes), seconds=int(seconds or 0))
    return -delta if sign == "-" else delta


def fmt_offset(offset: timedelta) -> str:
    sign = "-" if offset < timedelta(0) else "+"
    total = abs(int(offset.total_seconds()))
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{sign}{hours:02d}:{minutes:02d}" + (f":{seconds:02d}" if seconds else "")


def check_year(value: dt.datetime) -> dt.datetime:
    if value.year > MAX_YEAR:
        raise ValueError(f"dates after year {MAX_YEAR} are not supported")
    return value


class Moment(Strict):
    """A wall-clock or explicit-offset time, resolved per ADR-0008."""

    datetime: dt.datetime = Field(
        description="Without an offset it is local wall-clock time at the place (ADR-0008); with "
        "an offset (e.g. -03:00 or Z) it is used as is.",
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

    @field_validator("datetime")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @field_validator("utc_offset")
    @classmethod
    def _offset_format(cls, value: str | None) -> str | None:
        if value is not None:
            parse_offset(value)
        return value

    @model_validator(mode="after")
    def _consistent_time(self) -> Self:
        aware = self.datetime.tzinfo is not None
        if aware and self.utc_offset is not None:
            raise ValueError("give the offset either in datetime or in utc_offset, not both")
        if self.fold is not None and (aware or self.utc_offset is not None):
            raise ValueError("fold only applies to a local time resolved by the place's time zone")
        return self

    def resolve(self, zone: str) -> geo.ResolvedTime:
        return geo.resolve_local_time(
            self.datetime,
            zone,
            utc_offset=parse_offset(self.utc_offset) if self.utc_offset else None,
            fold=self.fold,
        )


class Subject(Moment):
    """A birth: time and place (ADR-0033)."""

    location: Location


class LocatedMoment(Moment):
    """A moment with an optional place; the place defaults to the request's main subject."""

    location: Location | None = Field(default=None, description="Default: the (first) birth place")


# --- options -------------------------------------------------------------------------------


class ChartOptions(Strict):
    zodiac: Zodiac = Zodiac.TROPICAL
    ayanamsa: Ayanamsa | None = Field(
        default=None, description="Sidereal zodiac only; default lahiri"
    )
    house_system: HouseSystem = HouseSystem.PLACIDUS
    node: NodeType = NodeType.TRUE
    lilith: LilithType = LilithType.MEAN
    observer: Observer = Observer.GEOCENTRIC
    rulership: domain.Rulership = Field(
        default=domain.Rulership.MODERN,
        description="Sign rulers: dignities and house rulers (ADR-0047, ADR-0051)",
    )
    fortune: domain.FortuneFormula = Field(
        default=domain.FortuneFormula.REVERSED,
        description="Part of Fortune at night: reversed (Asc + Sun - Moon) or day_formula",
    )
    lots: list[domain.LotName] = Field(
        default_factory=lambda: list(domain.EXTRA_LOTS),
        description="Lots of Paulus besides Fortune, which is always first (ADR-0073); default "
        "all six, [] for Fortune only. Reversed at night when `fortune` is reversed",
    )

    @field_validator("lots")
    @classmethod
    def _extra_lots(cls, value: list[domain.LotName]) -> list[domain.LotName]:
        if domain.LotName.FORTUNE in value:
            raise ValueError("the Part of Fortune is always computed; do not list it")
        if len(set(value)) != len(value):
            raise ValueError("lots must not repeat")
        return value

    @model_validator(mode="after")
    def _ayanamsa_needs_sidereal(self) -> Self:
        if self.ayanamsa is not None and self.zodiac is not Zodiac.SIDEREAL:
            raise ValueError("ayanamsa requires zodiac 'sidereal'")
        return self

    def chart_settings(self, aspects: domain.AspectConfig | None = None) -> domain.ChartSettings:
        return domain.ChartSettings(
            zodiac=self.zodiac,
            ayanamsa=self.ayanamsa or Ayanamsa.LAHIRI,
            house_system=self.house_system,
            node=self.node,
            lilith=self.lilith,
            observer=self.observer,
            aspects=aspects or domain.AspectConfig(),
            rulership=self.rulership,
            fortune=self.fortune,
            lots=tuple(n for n in domain.EXTRA_LOTS if n in self.lots),
        )


class AspectOptions(Strict):
    """Aspect selection; subclasses fix the defaults (natal: ADR-0006; tight: ADR-0035/0036)."""

    DEFAULT_ASPECTS: ClassVar[tuple[AspectType, ...]] = tuple(AspectType)
    DEFAULT_ORB: ClassVar[float | None] = None  # None: the natal table of ADR-0006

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

    @model_validator(mode="after")
    def _consistent_aspects(self) -> Self:
        if self.aspects is not None and len(set(self.aspects)) != len(self.aspects):
            raise ValueError("aspects must not repeat")
        unused = set(self.orbs) - set(self.selected_aspects())
        if unused:
            raise ValueError(f"orbs given for aspects not requested: {sorted(unused)}")
        return self

    def selected_aspects(self) -> tuple[AspectType, ...]:
        return self.DEFAULT_ASPECTS if self.aspects is None else tuple(self.aspects)

    def aspect_config(self) -> domain.AspectConfig:
        default = self.DEFAULT_ORB
        orbs = {
            t: self.orbs.get(t, t.default_orb if default is None else default)
            for t in self.selected_aspects()
        }
        return domain.AspectConfig(
            types=tuple(orbs), orbs=orbs, luminary_orb_bonus=self.luminary_orb_bonus
        )


class DeclinationOptions(Strict):
    """Parallels and contraparallels, off by default (ADR-0059)."""

    declination_aspects: list[domain.DeclinationType] = Field(
        default_factory=list,
        description="parallel and/or contraparallel between bodies; default none",
    )
    declination_orb: float = Field(
        default=domain.aspects.DEFAULT_DECLINATION_ORB,
        ge=domain.aspects.MIN_DECLINATION_ORB,
        le=domain.aspects.MAX_DECLINATION_ORB,
        description="Orb of the declination aspects in degrees",
    )

    @field_validator("declination_aspects")
    @classmethod
    def _no_repeated_declination_aspects(
        cls, value: list[domain.DeclinationType]
    ) -> list[domain.DeclinationType]:
        return unique(value, "declination_aspects") or []

    def with_declinations(self, settings: domain.ChartSettings) -> domain.ChartSettings:
        return replace(
            settings,
            declination_aspects=tuple(self.declination_aspects),
            declination_orb=self.declination_orb,
        )


class DeclinationSettingsOut(BaseModel):
    declination_aspects: list[domain.DeclinationType]
    declination_orb: float


def declination_settings_fields(s: domain.ChartSettings) -> dict[str, Any]:
    return {
        "declination_aspects": list(s.declination_aspects),
        "declination_orb": s.declination_orb,
    }


class Asteroid(StrEnum):
    CERES = "ceres"
    PALLAS = "pallas"
    JUNO = "juno"
    VESTA = "vesta"


class NatalExtraOptions(DeclinationOptions):
    """Natal-only additions: declination aspects, asteroids, fixed stars (ADR-0059, ADR-0060)."""

    asteroids: list[Asteroid] = Field(
        default_factory=list, description="ceres, pallas, juno and/or vesta; default none"
    )
    fixed_stars: bool = Field(
        default=False, description="Report the 22 traditional stars conjunct a point (ADR-0060)"
    )
    star_orb: float = Field(
        default=domain.chart.DEFAULT_STAR_ORB,
        ge=domain.chart.MIN_STAR_ORB,
        le=domain.chart.MAX_STAR_ORB,
        description="Orb of the star conjunctions in degrees",
    )

    @field_validator("asteroids")
    @classmethod
    def _no_repeated_asteroids(cls, value: list[Asteroid]) -> list[Asteroid]:
        return unique(value, "asteroids") or []

    def with_extras(self, settings: domain.ChartSettings) -> domain.ChartSettings:
        chosen = {a.value for a in self.asteroids}
        return replace(
            self.with_declinations(settings),
            asteroids=tuple(p for p in domain.ASTEROIDS if p.value in chosen),
            fixed_stars=self.fixed_stars,
            star_orb=self.star_orb,
        )


class NatalExtraSettingsOut(DeclinationSettingsOut):
    asteroids: list[domain.ChartPoint]
    fixed_stars: bool
    star_orb: float


def natal_extra_settings_fields(s: domain.ChartSettings) -> dict[str, Any]:
    return {
        **declination_settings_fields(s),
        "asteroids": list(s.asteroids),
        "fixed_stars": s.fixed_stars,
        "star_orb": s.star_orb,
    }


class VoidOptions(Strict):
    """Which planets end a void-of-course Moon (ADR-0069)."""

    void_definition: vc.VoidDefinition = Field(
        default=vc.VoidDefinition.MODERN,
        description="modern (Sun to Pluto) or traditional (Sun to Saturn): the planets whose "
        "exact Ptolemaic aspects end a void-of-course Moon",
    )


class LastAspectOut(BaseModel):
    body: domain.ChartPoint
    type: AspectType


class VoidPeriodOut(BaseModel):
    """A void-of-course Moon (ADR-0069)."""

    start: Instant = Field(description="The last exact aspect, or the ingress into `sign`")
    end: Instant = Field(description="The ingress into `next_sign`")
    sign: domain.Sign = Field(description="The sign the Moon is void in")
    next_sign: domain.Sign
    last_aspect: LastAspectOut | None = Field(
        description="The Moon's last exact aspect in `sign`; null if it made none there"
    )
    hours: float

    @classmethod
    def of(cls, p: vc.VoidPeriod, zone: str | None) -> VoidPeriodOut:
        return cls(
            start=Instant.of(p.start_jd, zone),
            end=Instant.of(p.end_jd, zone),
            sign=p.sign,
            next_sign=p.next_sign,
            last_aspect=None
            if p.last_body is None or p.last_aspect is None
            else LastAspectOut(body=p.last_body, type=p.last_aspect),
            hours=(p.end_jd - p.start_jd) * 24.0,
        )


def natal_void(
    chart: domain.Chart, definition: vc.VoidDefinition
) -> tuple[vc.VoidPeriod | None, tuple[domain.ChartWarning, ...]]:
    """The void period containing a birth, in the chart's zodiac (ADR-0069), with the search's
    warnings whose code the chart does not already report."""
    s = chart.settings
    options = engine.CalcOptions(zodiac=s.zodiac, ayanamsa=s.ayanamsa)
    period, warnings = vc.void_at(chart.jd_ut, definition, options)
    known = {w.code for w in chart.warnings}
    return period, tuple(w for w in warnings if w.code not in known)


class HylegOptions(Strict):
    """Hyleg and alcocoden (ADR-0075)."""

    hyleg_method: hy.HylegMethod = Field(
        default=hy.HylegMethod.PTOLEMY,
        description="ptolemy (Tetrabiblos III.10, ADR-0075) or bonatti (ADR-0088)",
    )


class HylegOut(BaseModel):
    point: str = Field(description="sun, moon, ascendant, fortune, syzygy or a planet")
    step: hy.HylegStep = Field(description="The rule that chose it")
    aphetic_place: int | None = Field(description="1, 7, 9, 10 or 11; null if outside them")
    longitude: float
    sign: domain.Sign
    tie_broken: bool = Field(description="A tie for the ruler, broken in Chaldean order")


class HylegSettingsOut(BaseModel):
    hyleg_method: hy.HylegMethod


class AlcocodenScoreOut(BaseModel):
    name: domain.ChartPoint
    score: int


class AlcocodenOut(BaseModel):
    planets: list[domain.ChartPoint] = Field(
        description="Most dignity points at the hyleg's degree; several on a tie (ptolemy); "
        "the best-scoring planet aspecting the hyleg, or none (bonatti)"
    )
    scores: list[AlcocodenScoreOut]
    aspects_hyleg: list[bool] = Field(
        description="Per planet: whether it aspects the hyleg by whole-sign Ptolemaic aspect"
    )


def hyleg_fields(r: hy.HylegResult) -> dict[str, Any]:
    h, a = r.hyleg, r.alcocoden
    return {
        "hyleg": None
        if h is None
        else HylegOut(
            point=h.point,
            step=h.step,
            aphetic_place=h.aphetic_place,
            longitude=h.longitude,
            sign=h.sign,
            tie_broken=h.tie_broken,
        ),
        "alcocoden": AlcocodenOut(
            planets=list(a.planets),
            scores=[AlcocodenScoreOut(name=p, score=n) for p, n in a.scores],
            aspects_hyleg=list(a.aspects_hyleg),
        ),
    }


class AntisciaOptions(Strict):
    """Antiscia and contra-antiscia of the chart (ADR-0074)."""

    antiscia: bool = Field(default=True, description="Look for antiscia and contra-antiscia")
    antiscia_orb: float = Field(
        default=rc.DEFAULT_ANTISCIA_ORB,
        ge=rc.MIN_ANTISCIA_ORB,
        le=rc.MAX_ANTISCIA_ORB,
        description="Degrees between a point and another point's reflection",
    )

    def antiscia_orb_or_none(self) -> float | None:
        return self.antiscia_orb if self.antiscia else None


class AntisciaSettingsOut(BaseModel):
    antiscia: bool
    antiscia_orb: float


class ReceptionOut(BaseModel):
    first: domain.ChartPoint
    second: domain.ChartPoint
    kind: rc.ReceptionKind = Field(
        description="domicile, exaltation or mixed (one by domicile, the other by exaltation)"
    )


class AntisciaOut(BaseModel):
    first: domain.ChartPoint
    second: domain.ChartPoint
    type: rc.AntisciaType = Field(
        description="antiscion (across Cancer-Capricorn) or contra_antiscion (Aries-Libra)"
    )
    orb: float


def receptions_fields(r: rc.ReceptionsAndAntiscia) -> dict[str, Any]:
    return {
        "receptions": [
            ReceptionOut(first=x.first, second=x.second, kind=x.kind) for x in r.receptions
        ],
        "antiscia": [
            AntisciaOut(first=x.first, second=x.second, type=x.type, orb=x.orb) for x in r.antiscia
        ],
    }


class DignityOptions(Strict):
    """Tables of the traditional essential dignities (ADR-0072)."""

    triplicities: dg.TriplicityScheme = Field(
        default=dg.TriplicityScheme.DOROTHEAN,
        description="Triplicity rulers: dorothean (day, night, participating) or ptolemaic",
    )
    terms: dg.TermScheme = Field(
        default=dg.TermScheme.EGYPTIAN, description="Terms (bounds): egyptian or ptolemaic"
    )

    syzygy_degree: dg.SyzygyDegree = Field(
        default=dg.SyzygyDegree.MOON,
        description="Degree of a prenatal full moon (ADR-0078): the Moon's, or the luminary's "
        "above the horizon at the birth place (above_horizon, Ptolemy)",
    )

    def dignity_scheme(self) -> dg.DignityScheme:
        return dg.DignityScheme(self.triplicities, self.terms, self.syzygy_degree)


class EssentialDignityOut(BaseModel):
    """A traditional planet's five-fold essential dignities and Lilly's score (ADR-0072)."""

    name: domain.ChartPoint
    triplicity: bool = Field(description="Ruler of its sign's triplicity for the chart's sect")
    triplicity_rulers: list[domain.ChartPoint | None] = Field(
        description="Day, night and participating ruler (null in the ptolemaic scheme)"
    )
    term: domain.ChartPoint = Field(description="Ruler of the term (bound) at its degree")
    face: domain.ChartPoint = Field(description="Ruler of the face (decan), Chaldean order")
    dignities: list[dg.EssentialDignity] = Field(
        description="Held dignities and debilities, traditional rulers"
    )
    peregrine: bool = Field(description="No domicile, exaltation, triplicity, term or face")
    score: int = Field(
        description="Lilly: +5 domicile, +4 exaltation, +3 triplicity, +2 term, +1 face, "
        "-5 detriment, -4 fall, -5 peregrine"
    )

    @classmethod
    def of(cls, p: dg.PlanetDignities) -> EssentialDignityOut:
        return cls(
            name=p.point,
            triplicity=dg.EssentialDignity.TRIPLICITY in p.dignities,
            triplicity_rulers=list(p.triplicity_rulers),
            term=p.term,
            face=p.face,
            dignities=list(p.dignities),
            peregrine=p.peregrine,
            score=p.score,
        )


class AlmutenScoreOut(BaseModel):
    name: domain.ChartPoint
    score: int


class SyzygyOut(BaseModel):
    phase: lun.LunationPhase = Field(description="new or full")
    longitude: float = Field(description="The syzygy degree; see `syzygy_degree` (ADR-0078)")
    sign: domain.Sign
    time: Instant


class PrenatalSyzygyOut(BaseModel):
    """The last new or full moon before the birth (ADR-0078)."""

    phase: lun.LunationPhase = Field(description="new or full")
    time: Instant
    luminary: domain.ChartPoint = Field(
        description="Whose degree is used: moon, or sun for a full moon under above_horizon"
    )
    longitude: float
    sign: domain.Sign
    degree_in_sign: float
    house: int = Field(description="Natal house, in the request's house system")
    eclipse: bool = Field(description="An eclipse of the matching kind")

    @classmethod
    def of(cls, s: dg.PrenatalSyzygy, chart: domain.Chart, zone: str | None) -> PrenatalSyzygyOut:
        return cls(
            phase=s.phase,
            time=Instant.of(s.jd_ut, zone),
            luminary=s.luminary,
            longitude=s.position.longitude,
            sign=s.position.sign,
            degree_in_sign=s.position.degree_in_sign,
            house=dg.syzygy_house(s, chart),
            eclipse=s.eclipse,
        )


class AlmutenOut(BaseModel):
    """Almuten of the chart (almuten figuris, Ibn Ezra; ADR-0072)."""

    planets: list[domain.ChartPoint] = Field(description="The highest sum; several on a tie")
    scores: list[AlmutenScoreOut] = Field(
        description="Each planet's dignity points over the Sun, Moon, Ascendant, Part of "
        "Fortune and prenatal syzygy"
    )
    syzygy: SyzygyOut = Field(description="The last new or full moon before the birth")

    @classmethod
    def of(cls, a: dg.Almuten, zone: str | None) -> AlmutenOut:
        s = a.syzygy
        return cls(
            planets=list(a.planets),
            scores=[AlmutenScoreOut(name=p, score=n) for p, n in a.scores],
            syzygy=SyzygyOut(
                phase=s.phase,
                longitude=s.position.longitude,
                sign=s.position.sign,
                time=Instant.of(s.jd_ut, zone),
            ),
        )


class DignitySettingsOut(BaseModel):
    triplicities: dg.TriplicityScheme
    terms: dg.TermScheme
    syzygy_degree: dg.SyzygyDegree


class PatternOptions(Strict):
    """Aspect patterns, on by default (ADR-0068)."""

    aspect_patterns: list[domain.PatternType] = Field(
        default_factory=lambda: list(domain.PatternType),
        description="Patterns to look for, built from the chart's own aspects; default all, "
        "[] turns them off",
    )
    pattern_points: domain.PatternPoints = Field(
        default=domain.PatternPoints.PLANETS,
        description="planets (Sun to Pluto) or extended (also node, Chiron, Lilith, Ascendant, "
        "MC); stellia always count planets only",
    )
    stellium_min: int = Field(
        default=domain.patterns.DEFAULT_STELLIUM_MIN,
        ge=domain.patterns.MIN_STELLIUM_MIN,
        le=domain.patterns.MAX_STELLIUM_MIN,
        description="Planets in one sign or house that make a stellium",
    )

    @field_validator("aspect_patterns")
    @classmethod
    def _no_repeated_patterns(cls, value: list[domain.PatternType]) -> list[domain.PatternType]:
        return unique(value, "aspect_patterns") or []

    def with_patterns(self, settings: domain.ChartSettings) -> domain.ChartSettings:
        chosen = set(self.aspect_patterns)
        return replace(
            settings,
            patterns=domain.PatternSettings(
                types=tuple(t for t in domain.PatternType if t in chosen),
                points=self.pattern_points,
                stellium_min=self.stellium_min,
            ),
        )


class PatternSettingsOut(BaseModel):
    aspect_patterns: list[domain.PatternType]
    pattern_points: domain.PatternPoints
    stellium_min: int


def pattern_settings_fields(s: domain.ChartSettings) -> dict[str, Any]:
    return {
        "aspect_patterns": list(s.patterns.types),
        "pattern_points": s.patterns.points,
        "stellium_min": s.patterns.stellium_min,
    }


class AspectPatternOut(BaseModel):
    type: domain.PatternType
    points: list[domain.ChartPoint] = Field(description="In chart order")
    apex: domain.ChartPoint | None = Field(
        description="t_square, yod: the point aspecting both ends; kite: the grand-trine "
        "vertex opposite the fourth point"
    )
    max_orb: float | None = Field(description="Widest orb among its aspects; null for a stellium")
    basis: domain.StelliumBasis | None = Field(default=None, description="stellium: sign or house")
    sign: domain.Sign | None = Field(default=None, description="stellium by sign")
    house: int | None = Field(default=None, description="stellium by house")

    @classmethod
    def of(cls, p: domain.AspectPattern) -> AspectPatternOut:
        return cls(
            type=p.type,
            points=[domain.ChartPoint(n) for n in p.points],
            apex=None if p.apex is None else domain.ChartPoint(p.apex),
            max_orb=p.max_orb,
            basis=p.basis,
            sign=p.sign,
            house=p.house,
        )


class DeclinationAspectOut(BaseModel):
    first: domain.ChartPoint
    second: domain.ChartPoint
    type: domain.DeclinationType
    orb: float = Field(description="|d1 - d2| for a parallel, |d1 + d2| for a contraparallel")

    @classmethod
    def of(cls, a: domain.DeclinationAspect) -> DeclinationAspectOut:
        return cls(
            first=domain.ChartPoint(a.first),
            second=domain.ChartPoint(a.second),
            type=a.type,
            orb=a.orb,
        )


class TightAspectOptions(AspectOptions):
    """Transits and progressions: the five majors, 1° each (ADR-0035, ADR-0036)."""

    DEFAULT_ASPECTS: ClassVar[tuple[AspectType, ...]] = domain.MAJOR_ASPECTS
    DEFAULT_ORB: ClassVar[float | None] = 1.0

    aspects: list[AspectType] | None = Field(
        default=None, description="Aspects to look for; default the five majors"
    )
    orbs: dict[AspectType, Annotated[float, Field(ge=0, le=MAX_ORB)]] = Field(
        default_factory=dict, description="Per-aspect orb overrides in degrees; default 1"
    )


# --- responses -----------------------------------------------------------------------------


class OptionsOut(BaseModel):
    zodiac: Zodiac
    ayanamsa: Ayanamsa | None
    house_system: HouseSystem
    node: NodeType
    lilith: LilithType
    observer: Observer
    rulership: domain.Rulership
    fortune: domain.FortuneFormula
    lots: list[domain.LotName]


def options_fields(s: domain.ChartSettings) -> dict[str, Any]:
    """``OptionsOut`` fields of effective settings."""
    return {
        "zodiac": s.zodiac,
        "ayanamsa": s.ayanamsa if s.zodiac is Zodiac.SIDEREAL else None,
        "house_system": s.house_system,
        "node": s.node,
        "lilith": s.lilith,
        "observer": s.observer,
        "rulership": s.rulership,
        "fortune": s.fortune,
        "lots": list(s.lots),
    }


class AspectSettingsOut(BaseModel):
    aspects: list[AspectType]
    orbs: dict[AspectType, float]
    luminary_orb_bonus: float


def aspect_settings_fields(config: domain.AspectConfig) -> dict[str, Any]:
    """``AspectSettingsOut`` fields of an aspect configuration."""
    return {
        "aspects": list(config.types),
        "orbs": {t: config.orbs[t] for t in config.types},
        "luminary_orb_bonus": config.luminary_orb_bonus,
    }


class TimeInfo(BaseModel):
    local: str = Field(description="Wall-clock time as interpreted, with the offset used")
    utc: str
    utc_offset: str
    timezone: str | None = Field(description="IANA zone used; null with an explicit offset")
    source: geo.TimeSource
    julian_day_ut: float
    tzdb_version: str

    @classmethod
    def of(cls, resolved: geo.ResolvedTime, jd_ut: float) -> TimeInfo:
        return cls(
            local=resolved.local.isoformat(),
            utc=resolved.utc.isoformat().replace("+00:00", "Z"),
            utc_offset=fmt_offset(resolved.utc_offset),
            timezone=resolved.timezone,
            source=resolved.source,
            julian_day_ut=jd_ut,
            tzdb_version=geo.TZDB_VERSION,
        )


class Instant(BaseModel):
    """An instant found by a calculation (ADR-0033)."""

    utc: str = Field(description="UTC to the second (UT1 before 1972)")
    local: str | None = Field(description="Same instant in the place's time zone; null if none")
    julian_day_ut: float

    @classmethod
    def of(cls, jd_ut: float, zone: str | None) -> Instant:
        utc = engine.utc_from_jd_ut(jd_ut)
        return cls(
            utc=utc.isoformat().replace("+00:00", "Z"),
            local=utc.astimezone(geo.zone(zone)).isoformat() if zone else None,
            julian_day_ut=jd_ut,
        )


def instant(jd_ut: float | None, zone: str | None) -> Instant | None:
    return None if jd_ut is None else Instant.of(jd_ut, zone)


class LocationInfo(BaseModel):
    lat: float
    lon: float
    altitude_m: float
    place: Candidate | None = Field(description="The resolved place, for city or geoname_id")

    @classmethod
    def of(cls, located: Located) -> LocationInfo:
        p = located.point
        return cls(
            lat=p.latitude,
            lon=p.longitude,
            altitude_m=p.altitude_m,
            place=Candidate.of(located.place) if located.place else None,
        )


class ZodiacPoint(BaseModel):
    longitude: float = Field(description="Ecliptic longitude, degrees [0, 360)")
    sign: domain.Sign
    degree_in_sign: float = Field(description="Degrees [0, 30)")

    @classmethod
    def of(cls, pos: domain.ZodiacPosition) -> ZodiacPoint:
        return cls(longitude=pos.longitude, sign=pos.sign, degree_in_sign=pos.degree_in_sign)


class StarContactOut(BaseModel):
    point: domain.ChartPoint
    orb: float


class FixedStarOut(BaseModel):
    name: engine.FixedStar
    longitude: float = Field(description="Ecliptic longitude in the chart's zodiac, [0, 360)")
    sign: domain.Sign
    degree_in_sign: float = Field(description="Degrees [0, 30)")
    magnitude: float = Field(description="Visual magnitude; smaller is brighter")
    conjunctions: list[StarContactOut] = Field(description="Bodies and angles within star_orb")

    @classmethod
    def of(cls, s: domain.StarResult) -> FixedStarOut:
        return cls(
            name=s.star,
            **ZodiacPoint.of(s.position).model_dump(),
            magnitude=s.magnitude,
            conjunctions=[StarContactOut(point=c.point, orb=c.orb) for c in s.conjunctions],
        )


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
    dignities: list[domain.Dignity] = Field(
        description="Whole-sign essential dignities, possibly empty (ADR-0051)"
    )
    declination: float = Field(description="Degrees from the celestial equator, north positive")
    out_of_bounds: bool = Field(
        description="Declination beyond the true obliquity of the ecliptic (ADR-0059)"
    )

    @classmethod
    def of(cls, b: domain.BodyResult) -> BodyOut:
        if b.declination is None:
            raise ValueError(f"{b.point.value} has no declination")
        return cls(
            name=b.point,
            **ZodiacPoint.of(b.position).model_dump(),
            latitude=b.latitude,
            distance_au=b.distance_au,
            speed_longitude=b.speed_longitude,
            retrograde=b.retrograde,
            house=b.house,
            dignities=list(b.dignities),
            declination=b.declination,
            out_of_bounds=b.out_of_bounds,
        )


class PointInHouseOut(ZodiacPoint):
    house: int

    @classmethod
    def of_point(cls, p: domain.PointInHouse) -> PointInHouseOut:
        return cls(**ZodiacPoint.of(p.position).model_dump(), house=p.house)


class Angles(BaseModel):
    ascendant: ZodiacPoint
    mc: ZodiacPoint
    descendant: ZodiacPoint
    ic: ZodiacPoint
    vertex: PointInHouseOut = Field(
        description="The anti-vertex is its opposite (ADR-0051); not in aspects"
    )

    @classmethod
    def of(cls, angles: tuple[domain.AngleResult, ...], factors: domain.Factors) -> Angles:
        return cls(
            **{a.point.value: ZodiacPoint.of(a.position) for a in angles},
            vertex=PointInHouseOut.of_point(factors.vertex),
        )


class SectOut(BaseModel):
    chart: domain.SectName = Field(description="day or night")
    test: domain.SectTest = Field(
        description="ecliptic: Sun above the Ascendant-Descendant axis along the ecliptic"
    )


class LotOut(BaseModel):
    name: domain.LotName
    position: ZodiacPoint
    house: int


class LunarPhaseOut(BaseModel):
    name: domain.LunarPhaseName = Field(description="One of eight 45-degree phases")
    elongation: float = Field(description="Moon minus Sun, degrees [0, 360)")
    illumination: float | None = Field(
        description="Illuminated fraction of the disc, 0-1; null for composite and solar arc"
    )


def factors_fields(f: domain.Factors) -> dict[str, Any]:
    """The ``sect``, ``lots`` and ``lunar_phase`` fields of every chart-like response (ADR-0051)."""
    return {
        "sect": SectOut(chart=f.sect.chart, test=f.sect.test),
        "lots": [
            LotOut(name=lot.name, position=ZodiacPoint.of(lot.position), house=lot.house)
            for lot in f.lots
        ],
        "lunar_phase": LunarPhaseOut(
            name=f.lunar_phase.name,
            elongation=f.lunar_phase.elongation,
            illumination=f.lunar_phase.illumination,
        ),
    }


class Cusp(BaseModel):
    house: int
    longitude: float
    sign: domain.Sign
    degree_in_sign: float


class HousesOut(BaseModel):
    system: HouseSystem = Field(description="System used; differs from settings after fallback")
    cusps: list[Cusp]

    @classmethod
    def of(cls, houses: domain.HousesResult) -> HousesOut:
        return cls(
            system=houses.system,
            cusps=[
                Cusp(house=i, **ZodiacPoint.of(c).model_dump())
                for i, c in enumerate(houses.cusps, start=1)
            ],
        )


class AspectOut(BaseModel):
    first: domain.ChartPoint
    second: domain.ChartPoint
    type: AspectType
    aspect_class: domain.AspectClass = Field(description="major or minor (ADR-0005)")
    angle: float = Field(description="Exact angle of the aspect type")
    separation: float = Field(description="Actual angular distance, [0, 180]")
    orb: float = Field(description="|separation - angle|")
    motion: domain.AspectMotion

    @classmethod
    def of(cls, a: domain.Aspect) -> AspectOut:
        return cls(**aspect_fields(a), motion=a.motion)


def aspect_fields(a: domain.Aspect) -> dict[str, Any]:
    """Common aspect fields; ``first``/``second`` renamed by the endpoints that need to."""
    return {
        "first": domain.ChartPoint(a.first),
        "second": domain.ChartPoint(a.second),
        "type": a.type,
        "aspect_class": a.type.aspect_class,
        "angle": a.type.angle,
        "separation": a.separation,
        "orb": a.orb,
    }


class StaticAspectOut(BaseModel):
    """An aspect between frozen points: no motion (synastry, composite; ADR-0034)."""

    first: domain.ChartPoint
    second: domain.ChartPoint
    type: AspectType
    aspect_class: domain.AspectClass
    angle: float
    separation: float
    orb: float

    @classmethod
    def of(cls, a: domain.Aspect) -> StaticAspectOut:
        return cls(**aspect_fields(a))


class WarningOut(BaseModel):
    code: str
    message: str
    offsets: list[str] | None = Field(
        default=None, description="Both UTC offsets in play, for DST warnings"
    )


def warnings_out(
    times: tuple[geo.ResolvedTime, ...] = (),
    others: tuple[domain.ChartWarning, ...] = (),
) -> list[WarningOut]:
    """Time warnings first, then engine/domain warnings, each code once (ADR-0017, ADR-0033)."""
    seen: set[tuple[str, str]] = set()
    out: list[WarningOut] = []
    for resolved in times:
        for w in resolved.warnings:
            if (w.code, w.message) not in seen:
                seen.add((w.code, w.message))
                out.append(
                    WarningOut(
                        code=w.code,
                        message=w.message,
                        offsets=[fmt_offset(o) for o in w.offsets] or None,
                    )
                )
    for cw in others:
        if (cw.code, cw.message) not in seen:
            seen.add((cw.code, cw.message))
            out.append(WarningOut(code=cw.code, message=cw.message))
    for item in out:
        metrics.note_warning(item.code)  # counted per code when the request ends (ADR-0045)
    return out


class NatalOut(BaseModel):
    """A chart without its aspects, as context for another technique (ADR-0035..0038)."""

    time: TimeInfo
    location: LocationInfo
    bodies: list[BodyOut]
    angles: Angles
    houses: HousesOut
    sect: SectOut
    lots: list[LotOut]
    lunar_phase: LunarPhaseOut
    fixed_stars: list[FixedStarOut] = Field(
        description="Stars conjunct a natal point; empty unless requested (ADR-0060, ADR-0063)"
    )

    @classmethod
    def of(cls, chart: domain.Chart, resolved: geo.ResolvedTime, located: Located) -> NatalOut:
        return cls(
            time=TimeInfo.of(resolved, chart.jd_ut),
            location=LocationInfo.of(located),
            bodies=[BodyOut.of(b) for b in chart.bodies],
            angles=Angles.of(chart.angles, chart.factors),
            houses=HousesOut.of(chart.houses),
            **factors_fields(chart.factors),
            fixed_stars=[FixedStarOut.of(s) for s in chart.fixed_stars],
        )


@dataclass(frozen=True, slots=True)
class Natal:
    """A subject resolved and calculated."""

    located: Located
    resolved: geo.ResolvedTime
    chart: domain.Chart

    def out(self) -> NatalOut:
        return NatalOut.of(self.chart, self.resolved, self.located)


def natal(request: Request, subject: Subject, settings: domain.ChartSettings) -> Natal:
    located = locate(request, subject.location)
    resolved = subject.resolve(located.zone)
    return Natal(located, resolved, domain.calc_chart(resolved.utc, located.point, settings))


def moment_at(
    request: Request, moment: LocatedMoment, default: Located
) -> tuple[Located, geo.ResolvedTime, float]:
    """Resolve a moment at its own place or ``default``; return the place, time and JD UT."""
    located = default if moment.location is None else locate(request, moment.location)
    resolved = moment.resolve(located.zone)
    return located, resolved, engine.julian_day_ut(resolved.utc)


def utc_moment(value: dt.datetime) -> dt.datetime:
    """A query datetime with no place to give it a zone: naive is UTC (ADR-0039)."""
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def cached_json(
    body: BaseModel, if_none_match: str | None, *, exclude_none: bool = False
) -> Response:
    """JSON with ETag and the astronomy Cache-Control; 304 on a matching If-None-Match.
    ``exclude_none`` drops null fields, as the interpretation routes do."""
    content = body.model_dump_json(exclude_none=exclude_none)
    etag = '"' + hashlib.sha256(content.encode()).hexdigest()[:32] + '"'
    headers = {"ETag": etag, "Cache-Control": ASTRONOMY_CACHE_CONTROL}
    if if_none_match and etag_matches(if_none_match, etag):
        return Response(status_code=304, headers=headers)
    return Response(content, media_type="application/json", headers=headers)


def etag_matches(if_none_match: str, etag: str) -> bool:
    """RFC 9110 weak comparison, as required for If-None-Match."""
    if if_none_match.strip() == "*":
        return True
    return any(tag.strip().removeprefix("W/") == etag for tag in if_none_match.split(","))


class BodyName(StrEnum):
    """Chart bodies a client can pick (no south node: it mirrors the north node)."""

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
    LILITH = "lilith"
    CERES = "ceres"  # ADR-0063: the four asteroids of ADR-0060
    PALLAS = "pallas"
    JUNO = "juno"
    VESTA = "vesta"

    @property
    def point(self) -> domain.ChartPoint:
        return domain.ChartPoint(self.value)


def unique[T](values: list[T] | None, what: str) -> list[T] | None:
    if values is not None and len(set(values)) != len(values):
        raise ValueError(f"{what} must not repeat")
    return values


class BodyInNatalOut(BaseModel):
    """A transiting or progressed body, placed in the natal houses."""

    name: domain.ChartPoint
    longitude: float = Field(description="Ecliptic longitude, degrees [0, 360)")
    sign: domain.Sign
    degree_in_sign: float = Field(description="Degrees [0, 30)")
    latitude: float
    distance_au: float
    speed_longitude: float = Field(description="Degrees per day; negative when retrograde")
    retrograde: bool
    natal_house: int


def time_info_at(jd_ut: float, zone: str) -> TimeInfo:
    """``TimeInfo`` for a calculated instant (return, Davison), shown in ``zone``."""
    utc = engine.utc_from_jd_ut(jd_ut)
    local = utc.astimezone(geo.zone(zone))
    offset = local.utcoffset()
    assert offset is not None
    return TimeInfo(
        local=local.isoformat(),
        utc=utc.isoformat().replace("+00:00", "Z"),
        utc_offset=fmt_offset(offset),
        timezone=zone,
        source=geo.TimeSource.TIMEZONE,
        julian_day_ut=jd_ut,
        tzdb_version=geo.TZDB_VERSION,
    )
