"""Hyleg and alcocoden by Ptolemy's method (ADR-0075) and Bonatti's (ADR-0088).

No years and no lifespan are computed: ADR-0067 rules them out.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from astroengine.domain.chart import Chart, ChartPoint
from astroengine.domain.dignities import (
    CHALDEAN,
    PLANETS,
    EssentialDignities,
    degree_scores,
    term_ruler,
    triplicity_rulers,
)
from astroengine.domain.factors import EXALTATIONS, RULER_NAMES, LotName, Rulership, SectName
from astroengine.domain.lunations import LunationPhase
from astroengine.domain.zodiac import Sign, house_of, normalize, signed_delta, zodiac_position

P = ChartPoint
APHETIC_HOUSES = (1, 7, 9, 10, 11)
_PTOLEMAIC_SIGN_DISTANCES = frozenset({0, 2, 3, 4, 6, 8, 9, 10})


class HylegMethod(StrEnum):
    PTOLEMY = "ptolemy"  # default (ADR-0075)
    BONATTI = "bonatti"  # ADR-0088


class HylegStep(StrEnum):
    SUN = "sun"
    MOON = "moon"
    RULER = "ruler"
    ASCENDANT = "ascendant"
    FORTUNE = "fortune"
    SYZYGY = "syzygy"  # Bonatti: the degree of a prenatal new moon (ADR-0088)
    NONE = "none"  # Bonatti: no candidate qualifies


@dataclass(frozen=True, slots=True)
class Hyleg:
    point: str  # a ChartPoint value or "fortune"
    step: HylegStep
    aphetic_place: int | None
    longitude: float
    sign: Sign
    tie_broken: bool  # the ruler was chosen among tied planets (Chaldean order)


@dataclass(frozen=True, slots=True)
class Alcocoden:
    planets: tuple[ChartPoint, ...]
    scores: tuple[tuple[ChartPoint, int], ...]
    aspects_hyleg: tuple[bool, ...]  # per planet in ``planets``


@dataclass(frozen=True, slots=True)
class HylegResult:
    method: HylegMethod
    hyleg: Hyleg | None  # None only by Bonatti's method, when no candidate qualifies
    alcocoden: Alcocoden


def aphetic_place(longitude: float, ascendant: float) -> int | None:
    """The aphetic place (1, 7, 9, 10 or 11) holding ``longitude``, or None."""
    house = int(normalize(longitude - ascendant + 5.0) // 30.0) + 1
    return house if house in APHETIC_HOUSES else None


def _ptolemaic_aspect(a: float, b: float) -> bool:
    signs = tuple(Sign)
    distance = (signs.index(zodiac_position(a).sign) - signs.index(zodiac_position(b).sign)) % 12
    return distance in _PTOLEMAIC_SIGN_DISTANCES


def find_hyleg(
    chart: Chart, essential: EssentialDignities, method: HylegMethod = HylegMethod.PTOLEMY
) -> HylegResult:
    if method is HylegMethod.BONATTI:
        return _bonatti(chart, essential)
    scheme = essential.scheme
    sect = chart.factors.sect.chart
    lons = {b.point: b.position.longitude for b in chart.bodies}
    asc = next(a for a in chart.angles if a.point is P.ASCENDANT).position.longitude
    fortune = next(x for x in chart.factors.lots if x.name is LotName.FORTUNE)
    syzygy = essential.almuten.syzygy

    def hyleg(point: str, step: HylegStep, lon: float, tie: bool = False) -> Hyleg:
        return Hyleg(point, step, aphetic_place(lon, asc), lon, zodiac_position(lon).sign, tie)

    first, second = (P.SUN, P.MOON) if sect is SectName.DAY else (P.MOON, P.SUN)
    found: Hyleg | None = None
    for luminary in (first, second):
        if aphetic_place(lons[luminary], asc) is not None:
            found = hyleg(luminary.value, HylegStep(luminary.value), lons[luminary])
            break
    if found is None:
        third = asc if sect is SectName.DAY else fortune.position.longitude
        places = (lons[first], syzygy.position.longitude, third)
        totals = dict.fromkeys(PLANETS, 0)
        for place in places:
            for planet, points in degree_scores(place, sect, scheme).items():
                totals[planet] += points
        best = max(totals.values())
        tied = [p for p in CHALDEAN if totals[p] == best]
        ruler = next((p for p in tied if aphetic_place(lons[p], asc) is not None), None)
        if ruler is not None:
            found = hyleg(ruler.value, HylegStep.RULER, lons[ruler], len(tied) > 1)
    if found is None:
        if sect is SectName.NIGHT and syzygy.phase is LunationPhase.FULL:
            found = hyleg("fortune", HylegStep.FORTUNE, fortune.position.longitude)
        else:
            found = hyleg("ascendant", HylegStep.ASCENDANT, asc)

    scores = degree_scores(found.longitude, sect, scheme)
    top = max(scores.values())
    winners = tuple(p for p in PLANETS if scores[p] == top)
    alcocoden = Alcocoden(
        winners,
        tuple(scores.items()),
        tuple(_ptolemaic_aspect(lons[p], found.longitude) for p in winners),
    )
    return HylegResult(method, found, alcocoden)


# --- Bonatti (ADR-0088) ----------------------------------------------------------------------

_SUN_HOUSES_ANY = (1, 10, 11)
_SUN_HOUSES_MASCULINE = (7, 8, 9)
_MOON_HOUSES = (1, 2, 4, 5, 7, 8, 10, 11)
_ASPECT_ANGLES = (0.0, 60.0, 90.0, 120.0, 180.0)
CUSP_ALLOWANCE = 5.0  # ADR-0089: within 5 degrees before a cusp counts in the next house


def degree_rulers(longitude: float, essential: EssentialDignities) -> frozenset[ChartPoint]:
    """Domicile, exaltation, the three triplicity lords and the term lord of ``longitude``."""
    sign = zodiac_position(longitude).sign
    scheme = essential.scheme
    rulers = {
        P(RULER_NAMES[Rulership.TRADITIONAL][sign]),
        *(p for p in triplicity_rulers(scheme.triplicities, sign) if p is not None),
        term_ruler(scheme.terms, longitude),
    }
    rulers.update(p for p in PLANETS if EXALTATIONS.get(p.value) is sign)
    return frozenset(rulers)


def _aspect_orb(a: float, b: float) -> float:
    d = abs(signed_delta(a, b))
    return min(abs(d - x) for x in _ASPECT_ANGLES)


def _bonatti(chart: Chart, essential: EssentialDignities) -> HylegResult:
    sect = chart.factors.sect.chart
    scheme = essential.scheme
    lons = {b.point: b.position.longitude for b in chart.bodies if b.point in PLANETS}
    asc = next(a for a in chart.angles if a.point is P.ASCENDANT).position.longitude
    fortune = next(x for x in chart.factors.lots if x.name is LotName.FORTUNE).position.longitude
    syzygy = essential.almuten.syzygy

    def ruled(point: ChartPoint | None, lon: float) -> bool:
        return any(
            p is not point and _ptolemaic_aspect(lons[p], lon)
            for p in degree_rulers(lon, essential)
        )

    def masculine(lon: float) -> bool:
        return tuple(Sign).index(zodiac_position(lon).sign) % 2 == 0

    cusps = [c.longitude for c in chart.houses.cusps]

    def house(lon: float) -> int:
        return house_of(normalize(lon + CUSP_ALLOWANCE), cusps)

    def sun_ok() -> bool:
        lon = lons[P.SUN]
        house_ = house(lon)
        placed = house_ in _SUN_HOUSES_ANY or (house_ in _SUN_HOUSES_MASCULINE and masculine(lon))
        return placed and ruled(P.SUN, lon)

    def moon_ok() -> bool:
        lon = lons[P.MOON]
        return house(lon) in _MOON_HOUSES and not masculine(lon) and ruled(P.MOON, lon)

    def hyleg(point: str, step: HylegStep, lon: float) -> Hyleg:
        return Hyleg(point, step, aphetic_place(lon, asc), lon, zodiac_position(lon).sign, False)

    luminaries = [(P.SUN, sun_ok), (P.MOON, moon_ok)]
    if sect is SectName.NIGHT:
        luminaries.reverse()
    found: Hyleg | None = None
    for luminary, ok in luminaries:
        if ok():
            found = hyleg(luminary.value, HylegStep(luminary.value), lons[luminary])
            break
    new_moon = syzygy.phase is LunationPhase.NEW
    if found is None:
        pair = [(P.ASCENDANT, HylegStep.ASCENDANT, asc), (None, HylegStep.FORTUNE, fortune)]
        if not new_moon:
            pair.reverse()
        for point, step, lon in pair:
            if ruled(point, lon):
                found = hyleg(step.value, step, lon)
                break
    if found is None and new_moon and ruled(None, syzygy.position.longitude):
        found = hyleg("syzygy", HylegStep.SYZYGY, syzygy.position.longitude)

    if found is None:
        return HylegResult(HylegMethod.BONATTI, None, Alcocoden((), (), ()))
    scores = degree_scores(found.longitude, sect, scheme)
    own = None if found.point in ("ascendant", "fortune", "syzygy") else P(found.point)
    aspecting = [p for p in PLANETS if p is not own and _ptolemaic_aspect(lons[p], found.longitude)]
    if not aspecting:
        return HylegResult(HylegMethod.BONATTI, found, Alcocoden((), tuple(scores.items()), ()))
    best = max(aspecting, key=lambda p: (scores[p], -_aspect_orb(lons[p], found.longitude)))
    return HylegResult(
        HylegMethod.BONATTI, found, Alcocoden((best,), tuple(scores.items()), (True,))
    )
