"""Natal interpretation: picks the catalog texts that match a chart (ADR-0044)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from astroengine.domain import AspectType, Chart, ChartPoint, Sign
from astroengine.interpretation import vocabulary as v
from astroengine.interpretation.catalog import (
    ANGLES,
    ELEMENTS,
    MODALITIES,
    PLANETS,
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
    ASPECT = "aspect"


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


ELEMENT_OF: dict[Sign, str] = {s: ELEMENTS[i % 4] for i, s in enumerate(Sign)}
MODALITY_OF: dict[Sign, str] = {s: MODALITIES[i % 3] for i, s in enumerate(Sign)}
FAMILY_OF: dict[AspectType, Family] = {
    AspectType.CONJUNCTION: Family.CONJUNCTION,
    AspectType.SEXTILE: Family.FLOWING,
    AspectType.TRINE: Family.FLOWING,
    AspectType.SQUARE: Family.TENSE,
    AspectType.OPPOSITION: Family.TENSE,
}
# Emphasis weights (ADR-0044): Sun, Moon and Ascendant 2, Mercury to Pluto 1.
_WEIGHTS: dict[ChartPoint, int] = {p: 1 for p in PLANETS} | {
    ChartPoint.SUN: 2,
    ChartPoint.MOON: 2,
    ChartPoint.ASCENDANT: 2,
}
_ORDER = {p: i for i, p in enumerate(PLANETS + ANGLES)}


def interpret(chart: Chart, catalog: Catalog) -> tuple[Section, ...]:
    """Sections in ADR-0044's order: balance, angles, each planet in sign then house, the north
    node, aspects by increasing orb."""
    signs = {b.point: b.position.sign for b in chart.bodies}
    houses = {b.point: b.house for b in chart.bodies}
    signs |= {a.point: a.position.sign for a in chart.angles}

    out = list(_balance(signs, catalog))
    for angle in ANGLES:
        out.append(
            Section(
                SectionKind.ANGLE_IN_SIGN,
                v.in_sign(angle, signs[angle]),
                catalog.text("angle_in_sign", angle.value, signs[angle].value),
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
                catalog.text("body_in_sign", planet.value, sign.value),
                point=planet,
                sign=sign,
            )
        )
        out.append(
            Section(
                SectionKind.BODY_IN_HOUSE,
                v.in_house(planet, house),
                catalog.text("body_in_house", planet.value, str(house)),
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
                catalog.text("node", "sign", signs[node].value),
                point=node,
                sign=signs[node],
            )
        )
        out.append(
            Section(
                SectionKind.NODE_IN_HOUSE,
                v.in_house(node, houses[node]),
                catalog.text("node", "house", str(houses[node])),
                point=node,
                house=houses[node],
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
                    catalog.text("balance", "element_emphasis", e),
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
                    catalog.text("balance", "element_absence", e),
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
                    catalog.text("balance", "modality_emphasis", m),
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
        if first in ANGLES:
            continue  # Ascendant-MC: not an interpreted pair
        file = "angle_aspects" if second in ANGLES else "aspects"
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
