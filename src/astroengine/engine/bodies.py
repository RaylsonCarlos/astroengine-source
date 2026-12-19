"""Positions of the chart bodies (ADR-0005)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import swisseph as swe

from astroengine.engine.core import (
    EngineError,
    EngineWarning,
    EphemerisMode,
    engine_lock,
    ephemeris_used,
)
from astroengine.engine.options import CalcOptions, apply


class Body(StrEnum):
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
    MEAN_NODE = "mean_node"
    TRUE_NODE = "true_node"
    CHIRON = "chiron"
    MEAN_LILITH = "mean_lilith"  # Mean Black Moon, SE_MEAN_APOG
    OSCULATING_LILITH = "osculating_lilith"  # SE_OSCU_APOG
    CERES = "ceres"  # ADR-0060; in seas_18.se1, like Chiron
    PALLAS = "pallas"
    JUNO = "juno"
    VESTA = "vesta"

    @property
    def se_id(self) -> int:
        return _SE_IDS[self]


_SE_IDS: dict[Body, int] = {
    Body.SUN: swe.SUN,
    Body.MOON: swe.MOON,
    Body.MERCURY: swe.MERCURY,
    Body.VENUS: swe.VENUS,
    Body.MARS: swe.MARS,
    Body.JUPITER: swe.JUPITER,
    Body.SATURN: swe.SATURN,
    Body.URANUS: swe.URANUS,
    Body.NEPTUNE: swe.NEPTUNE,
    Body.PLUTO: swe.PLUTO,
    Body.MEAN_NODE: swe.MEAN_NODE,
    Body.TRUE_NODE: swe.TRUE_NODE,
    Body.CHIRON: swe.CHIRON,
    Body.MEAN_LILITH: swe.MEAN_APOG,
    Body.OSCULATING_LILITH: swe.OSCU_APOG,
    Body.CERES: swe.CERES,
    Body.PALLAS: swe.PALLAS,
    Body.JUNO: swe.JUNO,
    Body.VESTA: swe.VESTA,
}


class BodyUnavailableError(EngineError):
    """The body cannot be computed, e.g. Chiron without ``seas_*.se1`` or outside its range."""

    def __init__(self, body: Body, reason: str) -> None:
        super().__init__(f"{body.value}: {reason}")
        self.body = body
        self.reason = reason


@dataclass(frozen=True, slots=True)
class BodyPosition:
    """Ecliptic position of a body. Angles in degrees, distance in AU, speeds per day."""

    body: Body
    longitude: float  # [0, 360)
    latitude: float
    distance_au: float
    speed_longitude: float
    speed_latitude: float
    speed_distance_au: float
    ephemeris: EphemerisMode  # source actually used, from the returned flags
    declination: float = 0.0  # true equator of date, north positive (ADR-0059)

    @property
    def retrograde(self) -> bool:
        return self.speed_longitude < 0.0


@dataclass(frozen=True, slots=True)
class Positions:
    bodies: tuple[BodyPosition, ...]
    warnings: tuple[EngineWarning, ...]
    obliquity: float = 0.0  # true obliquity of the ecliptic at the date (ADR-0059)


def calc_positions(
    jd_ut: float,
    bodies: tuple[Body, ...],
    options: CalcOptions | None = None,
    *,
    optional: frozenset[Body] = frozenset(),
) -> Positions:
    """Compute ``bodies`` at Julian Day ``jd_ut`` (UT), in the order given.

    A body in ``optional`` that cannot be computed (Chiron without ``seas_*.se1`` or outside its
    date range) is left out with a ``body_unavailable`` warning (ADR-0017); any other body that
    cannot be computed raises ``BodyUnavailableError``.
    """
    options = options or CalcOptions()
    results: list[BodyPosition] = []
    unavailable: list[EngineWarning] = []
    with engine_lock():
        flags = swe.FLG_SWIEPH | swe.FLG_SPEED | apply(options)
        # Declination does not depend on the zodiac; topocentric stays (ADR-0059).
        eq_flags = (flags & ~swe.FLG_SIDEREAL & ~swe.FLG_SPEED) | swe.FLG_EQUATORIAL
        obliquity = swe.calc_ut(jd_ut, swe.ECL_NUT, 0)[0][0]
        for body in bodies:
            try:
                values, ret_flags = swe.calc_ut(jd_ut, body.se_id, flags)
            except swe.Error as exc:
                if body not in optional:
                    raise BodyUnavailableError(body, str(exc)) from exc
                unavailable.append(
                    EngineWarning(
                        code="body_unavailable",
                        message=(
                            f"{body.value} could not be computed and was left out: "
                            + str(exc).removeprefix("swisseph.calc_ut: ")
                        ),
                    )
                )
                continue
            lon, lat, dist, slon, slat, sdist = values
            declination = swe.calc_ut(jd_ut, body.se_id, eq_flags)[0][1]
            results.append(
                BodyPosition(
                    body=body,
                    longitude=lon % 360.0,
                    latitude=lat,
                    distance_au=dist,
                    speed_longitude=slon,
                    speed_latitude=slat,
                    speed_distance_au=sdist,
                    ephemeris=ephemeris_used(ret_flags),
                    declination=declination,
                )
            )
    return Positions(
        bodies=tuple(results),
        warnings=_warnings(results) + tuple(unavailable),
        obliquity=obliquity,
    )


def _warnings(results: list[BodyPosition]) -> tuple[EngineWarning, ...]:
    degraded = [r.body.value for r in results if r.ephemeris is EphemerisMode.MOSHIER]
    if not degraded:
        return ()
    return (
        EngineWarning(
            code="moshier_fallback",
            message=(
                "Swiss Ephemeris data files unavailable for this date; used the lower-precision "
                f"Moshier ephemeris for: {', '.join(degraded)}."
            ),
        ),
    )


def calc_longitude(
    jd_ut: float, body: Body, options: CalcOptions | None = None
) -> tuple[float, float, EphemerisMode]:
    """Longitude, longitude speed and ephemeris used for one body: the lean path for searches.

    Raises ``BodyUnavailableError`` when the body cannot be computed.
    """
    options = options or CalcOptions()
    with engine_lock():
        flags = swe.FLG_SWIEPH | swe.FLG_SPEED | apply(options)
        try:
            values, ret_flags = swe.calc_ut(jd_ut, body.se_id, flags)
        except swe.Error as exc:
            raise BodyUnavailableError(body, str(exc)) from exc
    return values[0] % 360.0, values[3], ephemeris_used(ret_flags)


def calc_declination(
    jd_ut: float, body: Body, options: CalcOptions | None = None
) -> tuple[float, float, EphemerisMode]:
    """Declination, its speed (degrees/day) and ephemeris used: declination searches (ADR-0063).

    Raises ``BodyUnavailableError`` when the body cannot be computed.
    """
    options = options or CalcOptions()
    with engine_lock():
        flags = swe.FLG_SWIEPH | swe.FLG_SPEED | apply(options)
        flags = (flags & ~swe.FLG_SIDEREAL) | swe.FLG_EQUATORIAL
        try:
            values, ret_flags = swe.calc_ut(jd_ut, body.se_id, flags)
        except swe.Error as exc:
            raise BodyUnavailableError(body, str(exc)) from exc
    return values[1], values[4], ephemeris_used(ret_flags)


def calc_equatorial(jd_ut: float, body: Body) -> tuple[float, float, EphemerisMode]:
    """Right ascension and declination (true equator of date, degrees) and the ephemeris used:
    astrocartography lines (ADR-0086). Geocentric and tropical by definition.

    Raises ``BodyUnavailableError`` when the body cannot be computed.
    """
    with engine_lock():
        flags = swe.FLG_SWIEPH | swe.FLG_EQUATORIAL
        try:
            values, ret_flags = swe.calc_ut(jd_ut, body.se_id, flags)
        except swe.Error as exc:
            raise BodyUnavailableError(body, str(exc)) from exc
    return values[0] % 360.0, values[1], ephemeris_used(ret_flags)


HELIOCENTRIC: tuple[tuple[str, int], ...] = (
    ("mercury", swe.MERCURY),
    ("venus", swe.VENUS),
    ("earth", swe.EARTH),
    ("mars", swe.MARS),
    ("jupiter", swe.JUPITER),
    ("saturn", swe.SATURN),
    ("uranus", swe.URANUS),
    ("neptune", swe.NEPTUNE),
    ("pluto", swe.PLUTO),
)


@dataclass(frozen=True, slots=True)
class HelioPosition:
    """Heliocentric ecliptic position (ADR-0087). Degrees, AU, degrees/day."""

    name: str
    longitude: float
    latitude: float
    distance_au: float
    speed_longitude: float
    ephemeris: EphemerisMode


def calc_heliocentric(
    jd_ut: float, options: CalcOptions | None = None
) -> tuple[HelioPosition, ...]:
    """Mercury to Pluto and the Earth seen from the Sun; the zodiac and ayanamsa of
    ``options`` apply, the observer does not."""
    base = CalcOptions() if options is None else options
    plain = CalcOptions(zodiac=base.zodiac, ayanamsa=base.ayanamsa)
    out: list[HelioPosition] = []
    with engine_lock():
        flags = swe.FLG_SWIEPH | swe.FLG_SPEED | swe.FLG_HELCTR | apply(plain)
        for name, se_id in HELIOCENTRIC:
            values, ret_flags = swe.calc_ut(jd_ut, se_id, flags)
            out.append(
                HelioPosition(
                    name,
                    values[0] % 360.0,
                    values[1],
                    values[2],
                    values[3],
                    ephemeris_used(ret_flags),
                )
            )
    return tuple(out)


def sidereal_time(jd_ut: float) -> float:
    """Greenwich apparent sidereal time as an angle in degrees [0, 360) (ADR-0086)."""
    with engine_lock():
        return (float(swe.sidtime(jd_ut)) * 15.0) % 360.0


def moon_illumination(jd_ut: float, options: CalcOptions | None = None) -> float:
    """Illuminated fraction (0-1) of the Moon's disc at ``jd_ut``, from ``swe_pheno_ut``.

    Topocentric when ``options`` asks for it; the zodiac does not change it (ADR-0051).
    """
    options = options or CalcOptions()
    with engine_lock():
        flags = swe.FLG_SWIEPH | apply(options)
        try:
            attr = swe.pheno_ut(jd_ut, swe.MOON, flags)
        except swe.Error as exc:
            raise BodyUnavailableError(Body.MOON, str(exc)) from exc
    return min(1.0, max(0.0, float(attr[1])))
