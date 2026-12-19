"""Hyleg and alcocoden by Ptolemy's method (ADR-0075).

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
)
from astroengine.domain.factors import LotName, SectName
from astroengine.domain.lunations import LunationPhase
from astroengine.domain.zodiac import Sign, normalize, zodiac_position

P = ChartPoint
APHETIC_HOUSES = (1, 7, 9, 10, 11)
_PTOLEMAIC_SIGN_DISTANCES = frozenset({0, 2, 3, 4, 6, 8, 9, 10})


class HylegMethod(StrEnum):
    PTOLEMY = "ptolemy"  # default and only method (ADR-0075)


class HylegStep(StrEnum):
    SUN = "sun"
    MOON = "moon"
    RULER = "ruler"
    ASCENDANT = "ascendant"
    FORTUNE = "fortune"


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
    hyleg: Hyleg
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
