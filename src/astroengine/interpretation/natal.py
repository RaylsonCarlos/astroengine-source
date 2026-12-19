"""Natal interpretation: picks the catalog texts that match a chart (ADR-0044)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from astroengine.domain import (
    ASTEROIDS,
    RULERS,
    AspectMotion,
    AspectType,
    Chart,
    ChartPoint,
    DeclinationAspect,
    DeclinationType,
    Dignity,
    FixedStar,
    Lot,
    LotName,
    LunarPhaseName,
    PatternType,
    SectName,
    Sign,
)
from astroengine.domain.dignities import EssentialDignities, syzygy_house
from astroengine.domain.hyleg import HylegResult
from astroengine.domain.lunations import LunationPhase
from astroengine.domain.receptions import AntisciaType, ReceptionKind, ReceptionsAndAntiscia
from astroengine.domain.void_of_course import VoidPeriod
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
    # ADR-0053
    SECT = "sect"
    LUNAR_PHASE = "lunar_phase"
    DIGNITY = "dignity"
    FORTUNE_IN_SIGN = "fortune_in_sign"
    FORTUNE_IN_HOUSE = "fortune_in_house"
    VERTEX_IN_SIGN = "vertex_in_sign"
    VERTEX_IN_HOUSE = "vertex_in_house"
    LUNATION_IN_HOUSE = "lunation_in_house"
    # ADR-0058..0060
    OUT_OF_BOUNDS = "out_of_bounds"
    ASTEROID_IN_SIGN = "asteroid_in_sign"
    ASTEROID_IN_HOUSE = "asteroid_in_house"
    FIXED_STAR = "fixed_star"
    DECLINATION_ASPECT = "declination_aspect"
    PROFECTION_HOUSE = "profection_house"
    LORD_OF_YEAR = "lord_of_year"
    # ADR-0062
    TRANSIT_WINDOW = "transit_window"
    # ADR-0065
    FIRDARIA_PERIOD = "firdaria_period"
    RELEASING_PERIOD = "releasing_period"
    # ADR-0066
    DIRECTION = "direction"
    # ADR-0068
    ASPECT_PATTERN = "aspect_pattern"
    # ADR-0069
    VOID_OF_COURSE = "void_of_course"
    # ADR-0071
    PROGRESSED_LUNAR_PHASE = "progressed_lunar_phase"
    # ADR-0072
    ALMUTEN = "almuten"
    PEREGRINE = "peregrine"
    # ADR-0073
    LOT_IN_HOUSE = "lot_in_house"
    # ADR-0074
    MUTUAL_RECEPTION = "mutual_reception"
    ANTISCION = "antiscion"
    # ADR-0075
    HYLEG = "hyleg"
    ALCOCODEN = "alcocoden"
    # ADR-0076
    PROFECTION_MONTH = "profection_month"
    # ADR-0077
    PLANETARY_DAY = "planetary_day"
    PLANETARY_HOUR = "planetary_hour"
    # ADR-0078
    PRENATAL_SYZYGY = "prenatal_syzygy"
    HORARY_CONSIDERATION = "horary_consideration"  # ADR-0081
    HORARY_QUESITED = "horary_quesited"
    HORARY_PERFECTION = "horary_perfection"  # ADR-0082
    INGRESS = "ingress"  # ADR-0085
    ASTROCARTOGRAPHY_LINE = "astrocartography_line"  # ADR-0086


class Owner(StrEnum):
    """Whose point a synastry overlay places in the other person's houses (ADR-0048)."""

    FIRST = "first"
    SECOND = "second"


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
    jd_ut: float | None = None  # transit search, lunations: the exact moment
    dignity: Dignity | None = None  # ADR-0053
    sect: SectName | None = None
    phase: LunarPhaseName | LunationPhase | None = None  # lunar_phase or lunation_in_house
    declination_aspect: DeclinationType | None = None  # ADR-0059
    star: FixedStar | None = None  # ADR-0060
    # ADR-0062, transit_window: entering and leaving orb (None: open at the search bounds),
    # the exact hits inside, and whether some hit was retrograde.
    start_jd: float | None = None
    end_jd: float | None = None
    exact_jd: tuple[float, ...] | None = None
    retrograde_passes: bool | None = None
    # ADR-0065: time lords (start_jd/end_jd give the period)
    sub_lord: ChartPoint | None = None
    level: int | None = None
    lot: str | None = None
    angle_from_fortune: int | None = None
    loosing_of_bond: bool | None = None
    # ADR-0066: primary directions (jd_ut gives the moment)
    promissor: ChartPoint | None = None
    significator: ChartPoint | None = None
    direction_motion: str | None = None
    arc: float | None = None
    age: float | None = None
    # ADR-0068: aspect patterns (sign or house for a stellium)
    pattern: PatternType | None = None
    points: tuple[ChartPoint, ...] | None = None
    apex: ChartPoint | None = None
    # ADR-0069: void-of-course Moon (start_jd/end_jd give the period; aspect the last aspect)
    last_body: ChartPoint | None = None
    reception: ReceptionKind | None = None  # ADR-0074
    antiscia: AntisciaType | None = None
    consideration: str | None = None  # ADR-0081: horary_consideration code
    outcome: str | None = None  # ADR-0082: horary_perfection outcome
    line: str | None = None  # ADR-0086: asc, dsc, mc or ic
    distance_km: float | None = None


ELEMENT_OF: dict[Sign, str] = {s: ELEMENTS[i % 4] for i, s in enumerate(Sign)}
MODALITY_OF: dict[Sign, str] = {s: MODALITIES[i % 3] for i, s in enumerate(Sign)}
FAMILY_OF: dict[AspectType, Family] = {
    AspectType.CONJUNCTION: Family.CONJUNCTION,
    AspectType.SEXTILE: Family.FLOWING,
    AspectType.TRINE: Family.FLOWING,
    AspectType.SQUARE: Family.TENSE,
    AspectType.OPPOSITION: Family.TENSE,
} | {t: Family.MINOR for t in AspectType if t.aspect_class == "minor"}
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


def _lot_sections(lots: Iterable[Lot], catalog: Catalog) -> list[Section]:
    """The lots of Paulus besides Fortune, each in its house (ADR-0073)."""
    return [
        Section(
            SectionKind.LOT_IN_HOUSE,
            v.paulus_lot(lot.name, lot.position.sign, lot.house),
            catalog.text("natal/lots", lot.name.value, f"h{lot.house}"),
            sign=lot.position.sign,
            house=lot.house,
            lot=lot.name.value,
        )
        for lot in lots
        if lot.name is not LotName.FORTUNE
    ]


def interpret(
    chart: Chart,
    catalog: Catalog,
    void: VoidPeriod | None = None,
    essential: EssentialDignities | None = None,
    linked: ReceptionsAndAntiscia | None = None,
    giver: HylegResult | None = None,
) -> tuple[Section, ...]:
    """Sections in ADR-0047's order with ADR-0053's and phase 10's additions: balance, sect,
    lunar phase, angles, each planet in sign, in house, its dignities and whether it is out of
    bounds, the north node, Chiron, Lilith, the requested asteroids, the Part of Fortune and the
    Vertex, fixed stars on points, house rulers, aspects by increasing orb, then parallels and
    contraparallels by increasing orb, then aspect patterns (ADR-0068). ``void``, the void
    period containing the birth, adds a section after the lunar phase (ADR-0069). ``essential``
    adds a peregrine section after each peregrine planet's dignities, and the almuten after
    the planets (ADR-0072). ``linked`` ends the reading with the mutual receptions and the
    antiscia (ADR-0074). ``giver`` adds the hyleg and the alcocoden after the almuten
    (ADR-0075), and ``essential`` the prenatal syzygy after them (ADR-0078)."""
    signs = {b.point: b.position.sign for b in chart.bodies}
    houses = {b.point: b.house for b in chart.bodies}
    dignities = {b.point: b.dignities for b in chart.bodies}
    out_of_bounds = {b.point for b in chart.bodies if b.out_of_bounds}
    peregrine = set() if essential is None else {p.point for p in essential.planets if p.peregrine}
    signs |= {a.point: a.position.sign for a in chart.angles}
    factors = chart.factors

    out = list(_balance(signs, catalog))
    out.append(
        Section(
            SectionKind.SECT,
            v.sect(factors.sect.chart),
            catalog.text("natal/sect", "chart", factors.sect.chart.value),
            sect=factors.sect.chart,
        )
    )
    phase = factors.lunar_phase.name
    out.append(
        Section(
            SectionKind.LUNAR_PHASE,
            v.lunar_phase(phase),
            catalog.text("natal/lunar_phase", "phase", phase.value),
            phase=phase,
        )
    )
    if void is not None:
        out.append(void_section(void, catalog, natal=True))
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
        for kind in dignities[planet]:
            out.append(
                Section(
                    SectionKind.DIGNITY,
                    v.dignity(planet, kind),
                    catalog.text("natal/dignities", planet.value, kind.value),
                    point=planet,
                    sign=sign,
                    dignity=kind,
                )
            )
        if planet in peregrine:
            out.append(
                Section(
                    SectionKind.PEREGRINE,
                    v.peregrine(planet),
                    catalog.text("natal/peregrine", "peregrine", planet.value),
                    point=planet,
                    sign=sign,
                )
            )
        if planet in out_of_bounds and planet is not ChartPoint.SUN:
            out.append(
                Section(
                    SectionKind.OUT_OF_BOUNDS,
                    v.out_of_bounds(planet),
                    catalog.text("natal/out_of_bounds", "out_of_bounds", planet.value),
                    point=planet,
                )
            )
    for planet in () if essential is None else essential.almuten.planets:
        out.append(
            Section(
                SectionKind.ALMUTEN,
                v.almuten(planet),
                catalog.text("natal/almuten", "almuten", planet.value),
                point=planet,
            )
        )
    if giver is not None:
        out.extend(hyleg_sections(giver, catalog))
    if essential is not None:
        s = essential.almuten.syzygy
        out.append(
            Section(
                SectionKind.PRENATAL_SYZYGY,
                v.prenatal_syzygy(s.phase, s.position.sign),
                catalog.text("natal/syzygy", s.phase.value, s.position.sign.value),
                sign=s.position.sign,
                house=syzygy_house(s, chart),
                phase=s.phase,
                start_jd=s.jd_ut,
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
    for point in ASTEROIDS:
        if point not in signs:
            continue  # not requested, or outside the asteroid files' range (with a warning)
        out.append(
            Section(
                SectionKind.ASTEROID_IN_SIGN,
                v.in_sign(point, signs[point]),
                catalog.text("natal/asteroids", point.value, signs[point].value),
                point=point,
                sign=signs[point],
            )
        )
        out.append(
            Section(
                SectionKind.ASTEROID_IN_HOUSE,
                v.in_house(point, houses[point]),
                catalog.text("natal/asteroids", point.value, f"h{houses[point]}"),
                point=point,
                house=houses[point],
            )
        )
    fortune = next(lot for lot in factors.lots if lot.name is LotName.FORTUNE)
    for file, name, (in_sign, in_house), position, house in (
        (
            "natal/fortune",
            v.FORTUNE,
            (SectionKind.FORTUNE_IN_SIGN, SectionKind.FORTUNE_IN_HOUSE),
            fortune.position,
            fortune.house,
        ),
        (
            "natal/vertex",
            v.VERTEX,
            (SectionKind.VERTEX_IN_SIGN, SectionKind.VERTEX_IN_HOUSE),
            factors.vertex.position,
            factors.vertex.house,
        ),
    ):
        table = file.removeprefix("natal/")
        out.append(
            Section(
                in_sign,
                v.lot_in_sign(name, position.sign),
                catalog.text(file, table, position.sign.value),
                sign=position.sign,
            )
        )
        out.append(
            Section(
                in_house,
                v.lot_in_house(name, house),
                catalog.text(file, table, f"h{house}"),
                house=house,
            )
        )
        if name == v.FORTUNE:
            out.extend(_lot_sections(factors.lots, catalog))
    for star in chart.fixed_stars:
        for contact in star.conjunctions:
            out.append(
                Section(
                    SectionKind.FIXED_STAR,
                    v.fixed_star(contact.point, star.star),
                    catalog.text("natal/fixed_stars", "star", star.star.value),
                    point=contact.point,
                    sign=star.position.sign,
                    star=star.star,
                    orb=contact.orb,
                )
            )
    rulers = RULERS[chart.settings.rulership]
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
    out.extend(declination_sections(chart.declination_aspects, catalog))
    out.extend(pattern_sections(chart, catalog))
    if linked is not None:
        out.extend(reception_sections(linked, catalog))
    return tuple(out)


def void_section(void: VoidPeriod, catalog: Catalog, *, natal: bool = False) -> Section:
    """A void-of-course Moon: at birth (one text) or as a period (a text per sign, ADR-0069)."""
    if natal:
        title = v.natal_void_of_course(void.sign)
        text = catalog.text("natal/void_of_course", "moon", "void_of_course")
    else:
        title = v.void_of_course(void.sign, void.next_sign)
        text = catalog.text("void_of_course/sign", "sign", void.sign.value)
    return Section(
        SectionKind.VOID_OF_COURSE,
        title,
        text,
        sign=void.sign,
        aspect=void.last_aspect,
        start_jd=void.start_jd,
        end_jd=void.end_jd,
        last_body=void.last_body,
    )


def hyleg_sections(giver: HylegResult, catalog: Catalog) -> list[Section]:
    """The hyleg, then each alcocoden planet (ADR-0075)."""
    h = giver.hyleg
    if h is None:  # Bonatti: no candidate qualifies (ADR-0088)
        return [
            Section(SectionKind.HYLEG, v.NO_HYLEG, catalog.text("natal/hyleg", "hyleg", "none"))
        ]
    point = None if h.point in ("fortune", "syzygy") else ChartPoint(h.point)
    out = [
        Section(
            SectionKind.HYLEG,
            v.hyleg(h.point),
            catalog.text("natal/hyleg", "hyleg", h.step.value),
            point=point,
            sign=h.sign,
            house=h.aphetic_place,
        )
    ]
    out.extend(
        Section(
            SectionKind.ALCOCODEN,
            v.alcocoden(planet),
            catalog.text("natal/hyleg", "alcocoden", planet.value),
            point=planet,
        )
        for planet in giver.alcocoden.planets
    )
    return out


def reception_sections(linked: ReceptionsAndAntiscia, catalog: Catalog) -> list[Section]:
    """Mutual receptions in chart order, then antiscia by increasing orb (ADR-0074)."""
    out = [
        Section(
            SectionKind.MUTUAL_RECEPTION,
            v.mutual_reception(r.first, r.second, r.kind),
            catalog.text("natal/receptions", "reception", r.kind.value),
            first=r.first,
            second=r.second,
            reception=r.kind,
        )
        for r in linked.receptions
    ]
    out.extend(
        Section(
            SectionKind.ANTISCION,
            v.antiscion(a.first, a.second, a.type),
            catalog.text("natal/receptions", "antiscia", a.type.value),
            first=a.first,
            second=a.second,
            orb=a.orb,
            antiscia=a.type,
        )
        for a in linked.antiscia
    )
    return out


def pattern_sections(chart: Chart, catalog: Catalog) -> list[Section]:
    """One section per aspect pattern, in the chart's pattern order (ADR-0068)."""
    out: list[Section] = []
    for p in chart.aspect_patterns:
        points = tuple(ChartPoint(n) for n in p.points)
        apex = None if p.apex is None else ChartPoint(p.apex)
        out.append(
            Section(
                SectionKind.ASPECT_PATTERN,
                v.aspect_pattern(p.type, points, apex, p.sign, p.house),
                catalog.text("natal/patterns", "pattern", p.type.value),
                sign=p.sign,
                house=p.house,
                pattern=p.type,
                points=points,
                apex=apex,
            )
        )
    return out


# ADR-0059: a parallel reads as a conjunction, a contraparallel as an opposition.
DECLINATION_FAMILY = {
    DeclinationType.PARALLEL: Family.CONJUNCTION,
    DeclinationType.CONTRAPARALLEL: Family.TENSE,
}


def declination_sections(aspects: tuple[DeclinationAspect, ...], catalog: Catalog) -> list[Section]:
    """Parallels and contraparallels between planets, or a planet and Chiron or Lilith, through
    the pair's conjunction or tense text, by increasing orb; other pairs have no text."""
    out: list[tuple[float, int, int, Section]] = []
    for a in aspects:
        first, second = ChartPoint(a.first), ChartPoint(a.second)
        if first not in _ORDER or second not in _ORDER:
            continue
        if _ORDER[first] > _ORDER[second]:
            first, second = second, first
        if first in SENSITIVE:
            continue  # Chiron-Lilith: no text
        file = "natal/chiron_lilith_aspects" if second in SENSITIVE else "natal/aspects"
        if first in ANGLES or second in ANGLES:
            continue  # angles take no part in declination aspects
        text = catalog.text(file, f"{first.value}-{second.value}", DECLINATION_FAMILY[a.type].value)
        section = Section(
            SectionKind.DECLINATION_ASPECT,
            v.declination_aspect(first, a.type, second),
            text,
            first=first,
            second=second,
            declination_aspect=a.type,
            orb=a.orb,
        )
        out.append((a.orb, _ORDER[first], _ORDER[second], section))
    return [s for *_, s in sorted(out, key=lambda t: t[:3])]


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
