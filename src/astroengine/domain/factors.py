"""Essential dignities, sect, lots, Vertex and lunar phase (ADR-0051).

Pure functions of chart longitudes, so natal, returned, progressed and composite charts all use
the same rules (ADR-0055).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from astroengine.domain.zodiac import Sign, ZodiacPosition, house_of, normalize, zodiac_position


class Rulership(StrEnum):
    """Sign rulers (ADR-0047); also drives domicile and detriment (ADR-0051)."""

    MODERN = "modern"  # default: Pluto, Uranus, Neptune rule Scorpio, Aquarius, Pisces
    TRADITIONAL = "traditional"  # Sun to Saturn only


class FortuneFormula(StrEnum):
    """Part of Fortune in a night chart (ADR-0051)."""

    REVERSED = "reversed"  # default: Asc + Sun - Moon at night (Hellenistic)
    DAY_FORMULA = "day_formula"  # Asc + Moon - Sun always


class Dignity(StrEnum):
    DOMICILE = "domicile"
    EXALTATION = "exaltation"
    DETRIMENT = "detriment"
    FALL = "fall"


class SectName(StrEnum):
    DAY = "day"
    NIGHT = "night"


class SectTest(StrEnum):
    ECLIPTIC = "ecliptic"  # Sun above the Ascendant-Descendant axis, along the ecliptic


class LotName(StrEnum):
    FORTUNE = "fortune"


class LunarPhaseName(StrEnum):
    """Eight 45-degree sectors of the Moon's elongation from the Sun (ADR-0051)."""

    NEW = "new"
    CRESCENT = "crescent"
    FIRST_QUARTER = "first_quarter"
    GIBBOUS = "gibbous"
    FULL = "full"
    DISSEMINATING = "disseminating"
    LAST_QUARTER = "last_quarter"
    BALSAMIC = "balsamic"


_PHASES = tuple(LunarPhaseName)

# Sign rulers by point name; the chart module maps them to ChartPoint (no import cycle).
_TRADITIONAL: dict[Sign, str] = {
    Sign.ARIES: "mars",
    Sign.TAURUS: "venus",
    Sign.GEMINI: "mercury",
    Sign.CANCER: "moon",
    Sign.LEO: "sun",
    Sign.VIRGO: "mercury",
    Sign.LIBRA: "venus",
    Sign.SCORPIO: "mars",
    Sign.SAGITTARIUS: "jupiter",
    Sign.CAPRICORN: "saturn",
    Sign.AQUARIUS: "saturn",
    Sign.PISCES: "jupiter",
}
RULER_NAMES: dict[Rulership, dict[Sign, str]] = {
    Rulership.TRADITIONAL: _TRADITIONAL,
    Rulership.MODERN: _TRADITIONAL
    | {Sign.SCORPIO: "pluto", Sign.AQUARIUS: "uranus", Sign.PISCES: "neptune"},
}
# Exaltations of the seven traditional planets; falls are the opposite signs (ADR-0051).
EXALTATIONS: dict[str, Sign] = {
    "sun": Sign.ARIES,
    "moon": Sign.TAURUS,
    "mercury": Sign.VIRGO,
    "venus": Sign.PISCES,
    "mars": Sign.CAPRICORN,
    "jupiter": Sign.CANCER,
    "saturn": Sign.LIBRA,
}
_SIGNS = tuple(Sign)


def opposite(sign: Sign) -> Sign:
    return _SIGNS[(_SIGNS.index(sign) + 6) % 12]


def dignities(point: str, sign: Sign, rulership: Rulership) -> tuple[Dignity, ...]:
    """Whole-sign dignities of ``point`` in ``sign``, in Dignity order (ADR-0051).

    Points that rule no sign under ``rulership`` (nodes, Chiron, Lilith; Uranus to Pluto under
    ``traditional``) get none; Uranus to Pluto have no exaltation or fall.
    """
    rulers = RULER_NAMES[rulership]
    out: list[Dignity] = []
    if rulers[sign] == point:
        out.append(Dignity.DOMICILE)
    if EXALTATIONS.get(point) is sign:
        out.append(Dignity.EXALTATION)
    if rulers[opposite(sign)] == point:
        out.append(Dignity.DETRIMENT)
    exalted = EXALTATIONS.get(point)
    if exalted is not None and opposite(exalted) is sign:
        out.append(Dignity.FALL)
    return tuple(out)


@dataclass(frozen=True, slots=True)
class Sect:
    chart: SectName
    test: SectTest = SectTest.ECLIPTIC


@dataclass(frozen=True, slots=True)
class PointInHouse:
    position: ZodiacPosition
    house: int


@dataclass(frozen=True, slots=True)
class Lot:
    name: LotName
    position: ZodiacPosition
    house: int


@dataclass(frozen=True, slots=True)
class LunarPhase:
    name: LunarPhaseName
    elongation: float  # Moon - Sun, [0, 360)
    illumination: float | None  # 0-1; None when the chart is not a real sky (ADR-0055)


@dataclass(frozen=True, slots=True)
class Factors:
    sect: Sect
    lots: tuple[Lot, ...]
    vertex: PointInHouse
    lunar_phase: LunarPhase


def sect_of(sun: float, ascendant: float) -> SectName:
    """Day when the Sun is in the half from the Descendant through the MC to the Ascendant."""
    descendant = ascendant + 180.0
    return SectName.DAY if (sun - descendant) % 360.0 < 180.0 else SectName.NIGHT


def fortune(
    ascendant: float, sun: float, moon: float, sect: SectName, formula: FortuneFormula
) -> float:
    if sect is SectName.NIGHT and formula is FortuneFormula.REVERSED:
        return normalize(ascendant + sun - moon)
    return normalize(ascendant + moon - sun)


def lunar_phase_name(elongation: float) -> LunarPhaseName:
    return _PHASES[min(int(normalize(elongation) // 45.0), 7)]


def calc_factors(
    longitudes: Mapping[str, float],
    ascendant: float,
    vertex: float,
    cusps: Sequence[float],
    formula: FortuneFormula,
    illumination: float | None,
) -> Factors:
    """Sect, Part of Fortune, Vertex and lunar phase; ``longitudes`` holds "sun" and "moon"."""
    sun, moon = longitudes["sun"], longitudes["moon"]
    sect = sect_of(sun, ascendant)
    lot = fortune(ascendant, sun, moon, sect, formula)
    elongation = normalize(moon - sun)
    return Factors(
        sect=Sect(sect),
        lots=(Lot(LotName.FORTUNE, zodiac_position(lot), house_of(lot, cusps)),),
        vertex=PointInHouse(zodiac_position(vertex), house_of(vertex, cusps)),
        lunar_phase=LunarPhase(lunar_phase_name(elongation), elongation, illumination),
    )
