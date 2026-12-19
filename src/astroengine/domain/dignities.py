"""Traditional essential dignities: triplicities, terms, faces, Lilly's scores, peregrine planets
and the almuten of the chart (ADR-0072); the prenatal syzygy (ADR-0072, ADR-0078).

Tables of the seven traditional planets only; domicile and exaltation here always use the
traditional rulers, whatever ``Rulership`` the chart's ``dignities`` follow (ADR-0051).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain.chart import Chart, ChartPoint
from astroengine.domain.factors import (
    EXALTATIONS,
    RULER_NAMES,
    LotName,
    Rulership,
    SectName,
    opposite,
)
from astroengine.domain.lunations import Lunation, LunationPhase, find_lunations
from astroengine.domain.zodiac import Sign, ZodiacPosition, house_of, normalize, zodiac_position
from astroengine.engine import Body, CalcOptions, GeoPoint

P = ChartPoint
PLANETS = (P.SUN, P.MOON, P.MERCURY, P.VENUS, P.MARS, P.JUPITER, P.SATURN)
_SIGNS = tuple(Sign)


class TriplicityScheme(StrEnum):
    DOROTHEAN = "dorothean"  # default (ADR-0072)
    PTOLEMAIC = "ptolemaic"


class TermScheme(StrEnum):
    EGYPTIAN = "egyptian"  # default (ADR-0072)
    PTOLEMAIC = "ptolemaic"


class EssentialDignity(StrEnum):
    DOMICILE = "domicile"
    EXALTATION = "exaltation"
    TRIPLICITY = "triplicity"
    TERM = "term"
    FACE = "face"
    DETRIMENT = "detriment"
    FALL = "fall"


SCORES: dict[EssentialDignity, int] = {
    EssentialDignity.DOMICILE: 5,
    EssentialDignity.EXALTATION: 4,
    EssentialDignity.TRIPLICITY: 3,
    EssentialDignity.TERM: 2,
    EssentialDignity.FACE: 1,
    EssentialDignity.DETRIMENT: -5,
    EssentialDignity.FALL: -4,
}
PEREGRINE_SCORE = -5
_POSITIVE = (
    EssentialDignity.DOMICILE,
    EssentialDignity.EXALTATION,
    EssentialDignity.TRIPLICITY,
    EssentialDignity.TERM,
    EssentialDignity.FACE,
)

# Element of each sign, by its index modulo 4: fire, earth, air, water.
_ELEMENT = ("fire", "earth", "air", "water")
TRIPLICITIES: dict[TriplicityScheme, dict[str, tuple[P, P, P | None]]] = {
    # day, night, participating
    TriplicityScheme.DOROTHEAN: {
        "fire": (P.SUN, P.JUPITER, P.SATURN),
        "earth": (P.VENUS, P.MOON, P.MARS),
        "air": (P.SATURN, P.MERCURY, P.JUPITER),
        "water": (P.VENUS, P.MARS, P.MOON),
    },
    TriplicityScheme.PTOLEMAIC: {
        "fire": (P.SUN, P.JUPITER, None),
        "earth": (P.VENUS, P.MOON, None),
        "air": (P.SATURN, P.MERCURY, None),
        "water": (P.MARS, P.MARS, None),
    },
}

_S, _J, _M, _V, _ME = P.SATURN, P.JUPITER, P.MARS, P.VENUS, P.MERCURY
# Five bounds per sign, Aries to Pisces: (ruler, end degree).
TERMS: dict[TermScheme, tuple[tuple[tuple[P, int], ...], ...]] = {
    TermScheme.EGYPTIAN: (
        ((_J, 6), (_V, 12), (_ME, 20), (_M, 25), (_S, 30)),
        ((_V, 8), (_ME, 14), (_J, 22), (_S, 27), (_M, 30)),
        ((_ME, 6), (_J, 12), (_V, 17), (_M, 24), (_S, 30)),
        ((_M, 7), (_V, 13), (_ME, 19), (_J, 26), (_S, 30)),
        ((_J, 6), (_V, 11), (_S, 18), (_ME, 24), (_M, 30)),
        ((_ME, 7), (_V, 17), (_J, 21), (_M, 28), (_S, 30)),
        ((_S, 6), (_ME, 14), (_J, 21), (_V, 28), (_M, 30)),
        ((_M, 7), (_V, 11), (_ME, 19), (_J, 24), (_S, 30)),
        ((_J, 12), (_V, 17), (_ME, 21), (_S, 26), (_M, 30)),
        ((_ME, 7), (_J, 14), (_V, 22), (_S, 26), (_M, 30)),
        ((_ME, 7), (_V, 13), (_J, 20), (_M, 25), (_S, 30)),
        ((_V, 12), (_J, 16), (_ME, 19), (_M, 28), (_S, 30)),
    ),
    TermScheme.PTOLEMAIC: (  # as tabulated by Lilly, Christian Astrology
        ((_J, 6), (_V, 14), (_ME, 21), (_M, 26), (_S, 30)),
        ((_V, 8), (_ME, 15), (_J, 22), (_S, 26), (_M, 30)),
        ((_ME, 7), (_J, 14), (_V, 21), (_S, 25), (_M, 30)),
        ((_M, 6), (_J, 13), (_ME, 20), (_V, 27), (_S, 30)),
        ((_S, 6), (_ME, 13), (_V, 19), (_J, 25), (_M, 30)),
        ((_ME, 7), (_V, 13), (_J, 18), (_S, 24), (_M, 30)),
        ((_S, 6), (_V, 11), (_J, 19), (_ME, 24), (_M, 30)),
        ((_M, 6), (_J, 14), (_V, 21), (_ME, 27), (_S, 30)),
        ((_J, 8), (_V, 14), (_ME, 19), (_S, 25), (_M, 30)),
        ((_V, 6), (_ME, 12), (_J, 19), (_M, 25), (_S, 30)),
        ((_S, 6), (_ME, 12), (_V, 20), (_J, 25), (_M, 30)),
        ((_V, 8), (_J, 14), (_ME, 20), (_M, 26), (_S, 30)),
    ),
}
# Chaldean order, descending: the faces run through it from Mars at 0 Aries.
CHALDEAN = (P.SATURN, P.JUPITER, P.MARS, P.SUN, P.VENUS, P.MERCURY, P.MOON)


class SyzygyDegree(StrEnum):
    MOON = "moon"  # default (ADR-0072, ADR-0078): the Moon's degree
    ABOVE_HORIZON = "above_horizon"  # Ptolemy, Bonatti: a full moon's luminary above the horizon


@dataclass(frozen=True, slots=True)
class DignityScheme:
    triplicities: TriplicityScheme = TriplicityScheme.DOROTHEAN
    terms: TermScheme = TermScheme.EGYPTIAN
    syzygy: SyzygyDegree = SyzygyDegree.MOON


@dataclass(frozen=True, slots=True)
class PrenatalSyzygy:
    phase: LunationPhase  # new or full
    jd_ut: float
    luminary: P  # whose degree is used: the Moon, or the Sun for some full moons
    position: ZodiacPosition  # the syzygy degree
    eclipse: bool


def triplicity_rulers(scheme: TriplicityScheme, sign: Sign) -> tuple[P, P, P | None]:
    return TRIPLICITIES[scheme][_ELEMENT[_SIGNS.index(sign) % 4]]


def term_ruler(scheme: TermScheme, longitude: float) -> P:
    pos = zodiac_position(longitude)
    bounds = TERMS[scheme][_SIGNS.index(pos.sign)]
    return next(ruler for ruler, end in bounds if pos.degree_in_sign < end)


def face_ruler(longitude: float) -> P:
    decan = int(normalize(longitude) // 10.0) % 36
    return CHALDEAN[(2 + decan) % 7]


def _ruler(sign: Sign) -> P:
    return P(RULER_NAMES[Rulership.TRADITIONAL][sign])


def held(
    planet: P, longitude: float, sect: SectName, scheme: DignityScheme
) -> tuple[EssentialDignity, ...]:
    """The essential dignities and debilities ``planet`` holds at ``longitude``."""
    sign = zodiac_position(longitude).sign
    day, night, _ = triplicity_rulers(scheme.triplicities, sign)
    exalted = EXALTATIONS.get(planet.value)
    checks = {
        EssentialDignity.DOMICILE: _ruler(sign) is planet,
        EssentialDignity.EXALTATION: exalted is sign,
        EssentialDignity.TRIPLICITY: (day if sect is SectName.DAY else night) is planet,
        EssentialDignity.TERM: term_ruler(scheme.terms, longitude) is planet,
        EssentialDignity.FACE: face_ruler(longitude) is planet,
        EssentialDignity.DETRIMENT: _ruler(opposite(sign)) is planet,
        EssentialDignity.FALL: exalted is not None and opposite(exalted) is sign,
    }
    return tuple(d for d, ok in checks.items() if ok)


@dataclass(frozen=True, slots=True)
class PlanetDignities:
    point: P
    triplicity_rulers: tuple[P, P, P | None]
    term: P
    face: P
    dignities: tuple[EssentialDignity, ...]
    peregrine: bool
    score: int


@dataclass(frozen=True, slots=True)
class Almuten:
    planets: tuple[P, ...]  # the highest sum; several on a tie
    scores: tuple[tuple[P, int], ...]  # every planet, in PLANETS order
    syzygy: PrenatalSyzygy  # the prenatal new or full moon


@dataclass(frozen=True, slots=True)
class EssentialDignities:
    scheme: DignityScheme
    planets: tuple[PlanetDignities, ...]
    almuten: Almuten


def planet_dignities(
    planet: P, longitude: float, sect: SectName, scheme: DignityScheme
) -> PlanetDignities:
    dignities = held(planet, longitude, sect, scheme)
    peregrine = not any(d in _POSITIVE for d in dignities)
    score = sum(SCORES[d] for d in dignities) + (PEREGRINE_SCORE if peregrine else 0)
    return PlanetDignities(
        planet,
        triplicity_rulers(scheme.triplicities, zodiac_position(longitude).sign),
        term_ruler(scheme.terms, longitude),
        face_ruler(longitude),
        dignities,
        peregrine,
        score,
    )


def degree_scores(longitude: float, sect: SectName, scheme: DignityScheme) -> dict[P, int]:
    """Each planet's points (5/4/3/2/1) for its dignities at ``longitude``; no debilities."""
    out = dict.fromkeys(PLANETS, 0)
    for planet in PLANETS:
        for d in held(planet, longitude, sect, scheme):
            if d in _POSITIVE:
                out[planet] += SCORES[d]
    return out


def last_syzygy(chart: Chart) -> Lunation:
    """The last new or full moon before the birth, in the chart's zodiac."""
    options = CalcOptions(zodiac=chart.settings.zodiac, ayanamsa=chart.settings.ayanamsa)
    events, _ = find_lunations(
        chart.jd_ut - 17.0, chart.jd_ut, (LunationPhase.NEW, LunationPhase.FULL), options
    )
    return events[-1]


def prenatal_syzygy(chart: Chart, rule: SyzygyDegree, place: GeoPoint) -> PrenatalSyzygy:
    """The prenatal syzygy and its degree under ``rule`` (ADR-0078)."""
    s = last_syzygy(chart)
    luminary, position = P.MOON, s.position
    if (
        rule is SyzygyDegree.ABOVE_HORIZON
        and s.phase is LunationPhase.FULL
        and engine.apparent_altitude(s.jd_ut, Body.SUN, place) > 0.0
    ):
        luminary, position = P.SUN, zodiac_position(normalize(s.position.longitude + 180.0))
    return PrenatalSyzygy(s.phase, s.jd_ut, luminary, position, s.eclipse)


def syzygy_house(s: PrenatalSyzygy, chart: Chart) -> int:
    """The natal house of the syzygy degree, in the chart's house system."""
    return house_of(s.position.longitude, [c.longitude for c in chart.houses.cusps])


def essential_dignities(chart: Chart, scheme: DignityScheme, place: GeoPoint) -> EssentialDignities:
    sect = chart.factors.sect.chart
    longitudes = {b.point: b.position.longitude for b in chart.bodies}
    planets = tuple(planet_dignities(p, longitudes[p], sect, scheme) for p in PLANETS)
    ascendant = next(a for a in chart.angles if a.point is P.ASCENDANT).position.longitude
    fortune = next(lot for lot in chart.factors.lots if lot.name is LotName.FORTUNE)
    syzygy = prenatal_syzygy(chart, scheme.syzygy, place)
    places = (
        longitudes[P.SUN],
        longitudes[P.MOON],
        ascendant,
        fortune.position.longitude,
        syzygy.position.longitude,
    )
    totals = dict.fromkeys(PLANETS, 0)
    for lon in places:
        for planet, points in degree_scores(lon, sect, scheme).items():
            totals[planet] += points
    best = max(totals.values())
    almuten = Almuten(
        tuple(p for p in PLANETS if totals[p] == best),
        tuple(totals.items()),
        syzygy,
    )
    return EssentialDignities(scheme, planets, almuten)
