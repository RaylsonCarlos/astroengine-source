"""Natal interpretation: picks the catalog texts that match a chart (ADR-0044)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from astroengine.domain import AspectMotion, AspectType, Chart, ChartPoint, Sign
from astroengine.interpretation import vocabulary as v
from astroengine.interpretation.catalog import (
    ANGLES,
    ELEMENTS,
    MODALITIES,
    PLANETS,
    SENSITIVE,
    Catalog,
    Family,
)


class SectionKind(StrEnum):
    BALANCE = "balance"
    ANGLE_IN_SIGN = "angle_in_sign"
    BODY_IN_SIGN = "body_in_sign"
    BODY_IN_HOUSE = "body_in_house"
    NODE_IN_SIGN = "node_in_sign"
    NODE_IN_HOUSE = "node_in_house"
    CHIRON_IN_SIGN = "chiron_in_sign"
    CHIRON_IN_HOUSE = "chiron_in_house"
    LILITH_IN_SIGN = "lilith_in_sign"
    LILITH_IN_HOUSE = "lilith_in_house"
    HOUSE_RULER = "house_ruler"
    ASPECT = "aspect"
    # ADR-0048
    TRANSIT_ASPECT = "transit_aspect"
    TRANSIT_IN_HOUSE = "transit_in_house"
    SYNASTRY_ASPECT = "synastry_aspect"
    SYNASTRY_OVERLAY = "synastry_overlay"
    PROGRESSED_IN_SIGN = "progressed_in_sign"
    PROGRESSED_IN_HOUSE = "progressed_in_house"
    RETURN_ANGLE_IN_SIGN = "return_angle_in_sign"
    RETURN_IN_HOUSE = "return_in_house"


class Owner(StrEnum):
    """Whose point a synastry overlay places in the other person's houses (ADR-0048)."""

    FIRST = "first"
    SECOND = "second"


class Rulership(StrEnum):
    """Sign rulers for house rulers (ADR-0047)."""

    MODERN = "modern"  # default: Pluto, Uranus, Neptune rule Scorpio, Aquarius, Pisces
    TRADITIONAL = "traditional"  # Sun to Saturn only


class BalanceQuality(StrEnum):
    EMPHASIZED = "emphasized"
    ABSENT = "absent"


@dataclass(frozen=True, slots=True)
class Section:
    kind: SectionKind
    title: str
    text: str
    point: ChartPoint | None = None
    sign: Sign | None = None
    house: int | None = None
    first: ChartPoint | None = None
    second: ChartPoint | None = None
    aspect: AspectType | None = None
    orb: float | None = None
    element: str | None = None
    modality: str | None = None
    quality: BalanceQuality | None = None
    ruler: ChartPoint | None = None
    ruler_house: int | None = None
    transiting: ChartPoint | None = None
    natal: ChartPoint | None = None
    motion: AspectMotion | None = None
    owner: Owner | None = None
    jd_ut: float | None = None  # transit search: the moment of the exact aspect


ELEMENT_OF: dict[Sign, str] = {s: ELEMENTS[i % 4] for i, s in enumerate(Sign)}
MODALITY_OF: dict[Sign, str] = {s: MODALITIES[i % 3] for i, s in enumerate(Sign)}
FAMILY_OF: dict[AspectType, Family] = {
    AspectType.CONJUNCTION: Family.CONJUNCTION,
    AspectType.SEXTILE: Family.FLOWING,
    AspectType.TRINE: Family.FLOWING,
    AspectType.SQUARE: Family.TENSE,
    AspectType.OPPOSITION: Family.TENSE,
} | {t: Family.MINOR for t in AspectType if t.aspect_class == "minor"}
_TRADITIONAL: dict[Sign, ChartPoint] = {
    Sign.ARIES: ChartPoint.MARS,
    Sign.TAURUS: ChartPoint.VENUS,
    Sign.GEMINI: ChartPoint.MERCURY,
    Sign.CANCER: ChartPoint.MOON,
    Sign.LEO: ChartPoint.SUN,
    Sign.VIRGO: ChartPoint.MERCURY,
    Sign.LIBRA: ChartPoint.VENUS,
    Sign.SCORPIO: ChartPoint.MARS,
    Sign.SAGITTARIUS: ChartPoint.JUPITER,
    Sign.CAPRICORN: ChartPoint.SATURN,
    Sign.AQUARIUS: ChartPoint.SATURN,
    Sign.PISCES: ChartPoint.JUPITER,
}
RULERS: dict[Rulership, dict[Sign, ChartPoint]] = {
    Rulership.TRADITIONAL: _TRADITIONAL,
    Rulership.MODERN: _TRADITIONAL
    | {
        Sign.SCORPIO: ChartPoint.PLUTO,
        Sign.AQUARIUS: ChartPoint.URANUS,
        Sign.PISCES: ChartPoint.NEPTUNE,
    },
}
_SENSITIVE_KINDS = {
    ChartPoint.CHIRON: (SectionKind.CHIRON_IN_SIGN, SectionKind.CHIRON_IN_HOUSE),
    ChartPoint.LILITH: (SectionKind.LILITH_IN_SIGN, SectionKind.LILITH_IN_HOUSE),
}
# Emphasis weights (ADR-0044): Sun, Moon and Ascendant 2, Mercury to Pluto 1.
_WEIGHTS: dict[ChartPoint, int] = {p: 1 for p in PLANETS} | {
    ChartPoint.SUN: 2,
    ChartPoint.MOON: 2,
    ChartPoint.ASCENDANT: 2,
}
_ORDER = {p: i for i, p in enumerate(PLANETS + ANGLES + SENSITIVE)}


def interpret(
    chart: Chart, catalog: Catalog, rulership: Rulership = Rulership.MODERN
) -> tuple[Section, ...]:
    """Sections in ADR-0047's order: balance, angles, each planet in sign then house, the north
    node, Chiron, Lilith, house rulers, aspects by increasing orb."""
    signs = {b.point: b.position.sign for b in chart.bodies}
    houses = {b.point: b.house for b in chart.bodies}
    signs |= {a.point: a.position.sign for a in chart.angles}

    out = list(_balance(signs, catalog))
    for angle in ANGLES:
        out.append(
            Section(
                SectionKind.ANGLE_IN_SIGN,
                v.in_sign(angle, signs[angle]),
                catalog.text("natal/angle_in_sign", angle.value, signs[angle].value),
                point=angle,
                sign=signs[angle],
            )
        )
    for planet in PLANETS:
        sign, house = signs[planet], houses[planet]
        out.append(
            Section(
                SectionKind.BODY_IN_SIGN,
                v.in_sign(planet, sign),
                catalog.text("natal/body_in_sign", planet.value, sign.value),
                point=planet,
                sign=sign,
            )
        )
        out.append(
            Section(
                SectionKind.BODY_IN_HOUSE,
                v.in_house(planet, house),
                catalog.text("natal/body_in_house", planet.value, str(house)),
                point=planet,
                house=house,
            )
        )
    node = ChartPoint.NORTH_NODE
    if node in signs:
        out.append(
            Section(
                SectionKind.NODE_IN_SIGN,
                v.in_sign(node, signs[node]),
                catalog.text("natal/node", "sign", signs[node].value),
                point=node,
                sign=signs[node],
            )
        )
        out.append(
            Section(
                SectionKind.NODE_IN_HOUSE,
                v.in_house(node, houses[node]),
                catalog.text("natal/node", "house", str(houses[node])),
                point=node,
                house=houses[node],
            )
        )
    for point in SENSITIVE:
        if point not in signs:
            continue  # Chiron is absent in Moshier mode, with the chart's own warning
        in_sign, in_house = _SENSITIVE_KINDS[point]
        out.append(
            Section(
                in_sign,
                v.in_sign(point, signs[point]),
                catalog.text("natal/chiron_lilith", point.value, signs[point].value),
                point=point,
                sign=signs[point],
            )
        )
        out.append(
            Section(
                in_house,
                v.in_house(point, houses[point]),
                catalog.text("natal/chiron_lilith", point.value, f"h{houses[point]}"),
                point=point,
                house=houses[point],
            )
        )
    rulers = RULERS[rulership]
    for house, cusp in enumerate(chart.houses.cusps, start=1):
        ruler = rulers[cusp.sign]
        out.append(
            Section(
                SectionKind.HOUSE_RULER,
                v.house_ruler(ruler, house, houses[ruler]),
                catalog.text("natal/rulers", f"h{house}", f"h{houses[ruler]}"),
                house=house,
                ruler=ruler,
                ruler_house=houses[ruler],
            )
        )
    out.extend(_aspects(chart, catalog))
    return tuple(out)


def _balance(signs: dict[ChartPoint, Sign], catalog: Catalog) -> list[Section]:
    elements = dict.fromkeys(ELEMENTS, 0)
    modalities = dict.fromkeys(MODALITIES, 0)
    for point, weight in _WEIGHTS.items():
        elements[ELEMENT_OF[signs[point]]] += weight
        modalities[MODALITY_OF[signs[point]]] += weight
    present = {ELEMENT_OF[signs[p]] for p in PLANETS}
    out: list[Section] = []
    top = max(elements.values())
    for e in ELEMENTS:
        if elements[e] == top:
            out.append(
                Section(
                    SectionKind.BALANCE,
                    v.element_emphasis(e),
                    catalog.text("natal/balance", "element_emphasis", e),
                    element=e,
                    quality=BalanceQuality.EMPHASIZED,
                )
            )
    for e in ELEMENTS:
        if e not in present:
            out.append(
                Section(
                    SectionKind.BALANCE,
                    v.element_absence(e),
                    catalog.text("natal/balance", "element_absence", e),
                    element=e,
                    quality=BalanceQuality.ABSENT,
                )
            )
    top = max(modalities.values())
    for m in MODALITIES:
        if modalities[m] == top:
            out.append(
                Section(
                    SectionKind.BALANCE,
                    v.modality_emphasis(m),
                    catalog.text("natal/balance", "modality_emphasis", m),
                    modality=m,
                    quality=BalanceQuality.EMPHASIZED,
                )
            )
    return out


def _aspects(chart: Chart, catalog: Catalog) -> list[Section]:
    out: list[tuple[float, int, int, Section]] = []
    for a in chart.aspects:
        family = FAMILY_OF.get(a.type)
        first, second = ChartPoint(a.first), ChartPoint(a.second)
        if family is None or first not in _ORDER or second not in _ORDER:
            continue
        if _ORDER[first] > _ORDER[second]:
            first, second = second, first
        if first in SENSITIVE or (first in ANGLES and second in ANGLES):
            continue  # Ascendant-MC, Chiron-Lilith: not interpreted pairs (ADR-0047)
        if second in SENSITIVE:
            if family is Family.MINOR:
                continue  # Chiron and Lilith have texts for the major families only
            file = "natal/chiron_lilith_aspects"
        elif family is Family.MINOR:
            file = "natal/minor_aspects"
        else:
            file = "natal/angle_aspects" if second in ANGLES else "natal/aspects"
        text = catalog.text(file, f"{first.value}-{second.value}", family.value)
        section = Section(
            SectionKind.ASPECT,
            v.aspect(first, a.type, second),
            text,
            first=first,
            second=second,
            aspect=a.type,
            orb=a.orb,
        )
        out.append((a.orb, _ORDER[first], _ORDER[second], section))
    return [s for *_, s in sorted(out, key=lambda t: t[:3])]
