"""Fixed-star positions from ``sefstars.txt`` (ADR-0060)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

import swisseph as swe

from astroengine.engine.core import EngineError, engine_lock
from astroengine.engine.options import CalcOptions, apply


class FixedStar(StrEnum):
    """The 22 traditional stars of ADR-0060, by public name."""

    ALGOL = "algol"
    ALCYONE = "alcyone"
    ALDEBARAN = "aldebaran"
    RIGEL = "rigel"
    CAPELLA = "capella"
    BETELGEUSE = "betelgeuse"
    SIRIUS = "sirius"
    CANOPUS = "canopus"
    CASTOR = "castor"
    POLLUX = "pollux"
    PROCYON = "procyon"
    REGULUS = "regulus"
    SPICA = "spica"
    ARCTURUS = "arcturus"
    ZUBENELGENUBI = "zubenelgenubi"
    ZUBENESCHAMALI = "zubeneschamali"
    ANTARES = "antares"
    VEGA = "vega"
    ALTAIR = "altair"
    DENEB_ALGEDI = "deneb_algedi"
    FOMALHAUT = "fomalhaut"
    ACHERNAR = "achernar"

    @property
    def designation(self) -> str:
        """Bayer designation as ``sefstars.txt`` spells it: unambiguous, unlike the names."""
        return _DESIGNATIONS[self]


_DESIGNATIONS: dict[FixedStar, str] = {
    FixedStar.ALGOL: "bePer",
    FixedStar.ALCYONE: "etTau",
    FixedStar.ALDEBARAN: "alTau",
    FixedStar.RIGEL: "beOri",
    FixedStar.CAPELLA: "alAur",
    FixedStar.BETELGEUSE: "alOri",
    FixedStar.SIRIUS: "alCMa",
    FixedStar.CANOPUS: "alCar",
    FixedStar.CASTOR: "alGem",
    FixedStar.POLLUX: "beGem",
    FixedStar.PROCYON: "alCMi",
    FixedStar.REGULUS: "alLeo",
    FixedStar.SPICA: "alVir",
    FixedStar.ARCTURUS: "alBoo",
    FixedStar.ZUBENELGENUBI: "al-2Lib",
    FixedStar.ZUBENESCHAMALI: "beLib",
    FixedStar.ANTARES: "alSco",
    FixedStar.VEGA: "alLyr",
    FixedStar.ALTAIR: "alAql",
    FixedStar.DENEB_ALGEDI: "deCap",
    FixedStar.FOMALHAUT: "alPsA",
    FixedStar.ACHERNAR: "alEri",
}


class StarsUnavailableError(EngineError):
    """``sefstars.txt`` is missing or lacks a star."""


@dataclass(frozen=True, slots=True)
class StarPosition:
    star: FixedStar
    longitude: float  # [0, 360), in the zodiac of the options
    latitude: float
    magnitude: float


def calc_fixed_stars(
    jd_ut: float, stars: tuple[FixedStar, ...], options: CalcOptions | None = None
) -> tuple[StarPosition, ...]:
    """Positions of ``stars`` at ``jd_ut``, precession and proper motion included.

    Raises ``StarsUnavailableError`` when the star file cannot be read.
    """
    options = options or CalcOptions()
    out: list[StarPosition] = []
    with engine_lock():
        flags = swe.FLG_SWIEPH | apply(options)
        for star in stars:
            key = "," + star.designation
            try:
                values, _, _ = swe.fixstar2_ut(key, jd_ut, flags)
                magnitude, _ = swe.fixstar2_mag(key)
            except swe.Error as exc:
                raise StarsUnavailableError(str(exc)) from exc
            out.append(StarPosition(star, values[0] % 360.0, values[1], float(magnitude)))
    return tuple(out)
