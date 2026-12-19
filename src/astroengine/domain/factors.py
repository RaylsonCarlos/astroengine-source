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
    # ADR-0073: the other Hermetic lots of Paulus Alexandrinus, in this order
    SPIRIT = "spirit"
    EROS = "eros"
    NECESSITY = "necessity"
    COURAGE = "courage"
    VICTORY = "victory"
    NEMESIS = "nemesis"


EXTRA_LOTS: tuple[LotName, ...] = tuple(LotName)[1:]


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


def lot(ascendant: float, a: float, b: float, sect: SectName, formula: FortuneFormula) -> float:
    """Asc + a - b by day; Asc + b - a at night when ``formula`` reverses (ADR-0051, ADR-0073)."""
    if sect is SectName.NIGHT and formula is FortuneFormula.REVERSED:
        return normalize(ascendant + b - a)
    return normalize(ascendant + a - b)


def fortune(
    ascendant: float, sun: float, moon: float, sect: SectName, formula: FortuneFormula
) -> float:
    return lot(ascendant, moon, sun, sect, formula)


def spirit(
    ascendant: float, sun: float, moon: float, sect: SectName, formula: FortuneFormula
) -> float:
    """Lot of Spirit: the reverse of Fortune (ADR-0065, ADR-0073)."""
    return lot(ascendant, sun, moon, sect, formula)


def lot_longitudes(
    longitudes: Mapping[str, float],
    ascendant: float,
    sect: SectName,
    formula: FortuneFormula,
    names: Sequence[LotName],
) -> dict[LotName, float]:
    """Fortune and the requested lots of Paulus (ADR-0073); ``longitudes`` holds the seven
    planets by name when ``names`` asks for more than Fortune and Spirit."""
    sun, moon = longitudes["sun"], longitudes["moon"]
    f = fortune(ascendant, sun, moon, sect, formula)
    s = spirit(ascendant, sun, moon, sect, formula)
    formulas = {
        LotName.FORTUNE: lambda: f,
        LotName.SPIRIT: lambda: s,
        LotName.EROS: lambda: lot(ascendant, longitudes["venus"], s, sect, formula),
        LotName.NECESSITY: lambda: lot(ascendant, f, longitudes["mercury"], sect, formula),
        LotName.COURAGE: lambda: lot(ascendant, f, longitudes["mars"], sect, formula),
        LotName.VICTORY: lambda: lot(ascendant, longitudes["jupiter"], s, sect, formula),
        LotName.NEMESIS: lambda: lot(ascendant, f, longitudes["saturn"], sect, formula),
    }
    wanted = {LotName.FORTUNE, *names}
    return {name: formulas[name]() for name in LotName if name in wanted}


def lunar_phase_name(elongation: float) -> LunarPhaseName:
    return _PHASES[min(int(normalize(elongation) // 45.0), 7)]


def calc_factors(
    longitudes: Mapping[str, float],
    ascendant: float,
    vertex: float,
    cusps: Sequence[float],
    formula: FortuneFormula,
    illumination: float | None,
    lots: Sequence[LotName] = (),
) -> Factors:
    """Sect, Part of Fortune and the requested ``lots`` (ADR-0073), Vertex and lunar phase;
    ``longitudes`` holds the planets by name."""
    sun, moon = longitudes["sun"], longitudes["moon"]
    sect = sect_of(sun, ascendant)
    found = lot_longitudes(longitudes, ascendant, sect, formula, lots)
    elongation = normalize(moon - sun)
    return Factors(
        sect=Sect(sect),
        lots=tuple(
            Lot(name, zodiac_position(lon), house_of(lon, cusps)) for name, lon in found.items()
        ),
        vertex=PointInHouse(zodiac_position(vertex), house_of(vertex, cusps)),
        lunar_phase=LunarPhase(lunar_phase_name(elongation), elongation, illumination),
    )
