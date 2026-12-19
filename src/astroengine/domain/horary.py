"""Horary astrology: considerations before judgment, significators, accidental condition
(ADR-0081) and perfection between significators (ADR-0082), after Lilly."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.domain.aspects import (
    MAJOR_ASPECTS,
    AspectConfig,
    AspectMotion,
    AspectPoint,
    AspectType,
    find_aspects,
)
from astroengine.domain.chart import Chart, ChartPoint, ChartWarning
from astroengine.domain.dignities import (
    PLANETS,
    DignityScheme,
    EssentialDignities,
    EssentialDignity,
    held,
    triplicity_rulers,
)
from astroengine.domain.factors import RULER_NAMES, Rulership, SectName
from astroengine.domain.transits import solve_root
from astroengine.domain.void_of_course import VoidPeriod
from astroengine.domain.zodiac import Sign, normalize, signed_delta
from astroengine.engine import Body, CalcOptions

P = ChartPoint

# Lilly's orbs (Christian Astrology p. 107, the larger set); a moiety is half of one.
ORBS: dict[P, float] = {
    P.SATURN: 10.0,
    P.JUPITER: 12.0,
    P.MARS: 7.5,
    P.SUN: 17.0,
    P.VENUS: 8.0,
    P.MERCURY: 7.0,
    P.MOON: 12.5,
}
MEAN_SPEED: dict[P, float] = {
    P.SUN: 0.9856,
    P.MOON: 13.1764,
    P.MERCURY: 0.9856,
    P.VENUS: 0.9856,
    P.MARS: 0.5240,
    P.JUPITER: 0.0831,
    P.SATURN: 0.0335,
}
CAZIMI = 17.0 / 60.0
COMBUST = 8.5
UNDER_BEAMS = 17.0
VIA_COMBUSTA = (195.0, 225.0)  # 15 Libra to 15 Scorpio
MAX_DAYS = 400.0  # the farthest look-ahead of a perfection search (ADR-0082)
ANGULAR = frozenset({1, 4, 7, 10})
SUCCEDENT = frozenset({2, 5, 8, 11})
# Separation (a - b) wrapped to [0, 360) at each exact Ptolemaic aspect.
_TARGETS: tuple[tuple[float, AspectType], ...] = (
    (0.0, AspectType.CONJUNCTION),
    (60.0, AspectType.SEXTILE),
    (90.0, AspectType.SQUARE),
    (120.0, AspectType.TRINE),
    (180.0, AspectType.OPPOSITION),
    (240.0, AspectType.TRINE),
    (270.0, AspectType.SQUARE),
    (300.0, AspectType.SEXTILE),
)
_NATURES: dict[P, str] = {
    P.SATURN: "cold-dry",
    P.MARS: "hot-dry",
    P.SUN: "hot-dry",
    P.JUPITER: "hot-moist",
    P.VENUS: "cold-moist",
    P.MOON: "cold-moist",
    P.MERCURY: "mercury",  # no fixed nature: agrees only with itself
}
_BODIES = {p: Body(p.value) for p in PLANETS}
_POSITIVE = (
    EssentialDignity.DOMICILE,
    EssentialDignity.EXALTATION,
    EssentialDignity.TRIPLICITY,
    EssentialDignity.TERM,
    EssentialDignity.FACE,
)


class Consideration(StrEnum):
    ASC_EARLY = "asc_early"
    ASC_LATE = "asc_late"
    MOON_VOID = "moon_void"
    MOON_VIA_COMBUSTA = "moon_via_combusta"
    SATURN_IN_FIRST = "saturn_in_first"
    SATURN_IN_SEVENTH = "saturn_in_seventh"
    ASC_RULER_COMBUST = "asc_ruler_combust"
    HOUR_DISAGREES = "hour_disagrees"


class Angularity(StrEnum):
    ANGULAR = "angular"
    SUCCEDENT = "succedent"
    CADENT = "cadent"


class SolarCondition(StrEnum):
    CAZIMI = "cazimi"
    COMBUST = "combust"
    UNDER_BEAMS = "under_beams"
    FREE = "free"


class Role(StrEnum):
    QUERENT = "querent"
    CO_QUERENT = "co_querent"
    QUESITED = "quesited"


class PerfectionLimit(StrEnum):
    SIGN = "sign"  # default: before either significator leaves its sign
    NONE = "none"  # up to MAX_DAYS


class Outcome(StrEnum):
    REFRANATION = "refranation"
    PROHIBITION = "prohibition"
    PERFECTION = "perfection"
    TRANSLATION = "translation"
    COLLECTION = "collection"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class PlanetCondition:
    point: P
    house: int
    angularity: Angularity
    retrograde: bool
    speed_ratio: float  # |speed| / mean daily motion
    solar: SolarCondition | None  # None for the Sun
    score: int
    dignities: tuple[EssentialDignity, ...]


@dataclass(frozen=True, slots=True)
class Significator:
    role: Role
    planet: P
    house: int | None  # the house it signifies; None for the Moon as co-significator


@dataclass(frozen=True, slots=True)
class HourAgreement:
    ruler: P
    agrees: bool


@dataclass(frozen=True, slots=True)
class CurrentAspect:
    aspect: AspectType
    orb: float
    motion: AspectMotion


@dataclass(frozen=True, slots=True)
class PerfectionEvent:
    kind: Outcome  # never NONE
    jd_ut: float
    aspect: AspectType | None  # the aspect that perfects; None for refranation
    planet: P | None  # the third planet (translation, collection, prohibition) or the one
    # that stations (refranation)


@dataclass(frozen=True, slots=True)
class Perfection:
    first: P
    second: P
    current: CurrentAspect | None
    outcome: Outcome
    events: tuple[PerfectionEvent, ...]


@dataclass(frozen=True, slots=True)
class MoonAspect:
    planet: P
    aspect: AspectType
    jd_ut: float


@dataclass(frozen=True, slots=True)
class MoonCourse:
    last: MoonAspect | None  # the last exact aspect in her current sign
    next: tuple[MoonAspect, ...]  # every exact aspect before she leaves it
    sign_exit_jd: float


@dataclass(frozen=True, slots=True)
class Horary:
    considerations: tuple[tuple[Consideration, bool], ...]
    radical: bool
    hour: HourAgreement
    planets: tuple[PlanetCondition, ...]
    significators: tuple[Significator, ...]
    shared_ruler: bool
    perfection: Perfection | None
    moon: MoonCourse


# --- the sky over time ----------------------------------------------------------------------


class Sky:
    """Engine longitudes and speeds, cached by time, with the Moshier warning."""

    def __init__(self, options: CalcOptions) -> None:
        self.options = CalcOptions(zodiac=options.zodiac, ayanamsa=options.ayanamsa)
        self.warnings: dict[str, ChartWarning] = {}
        self._cache: dict[tuple[float, P], tuple[float, float]] = {}

    def __call__(self, jd_ut: float, planet: P) -> tuple[float, float]:
        key = (jd_ut, planet)
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        lon, speed, mode = engine.calc_longitude(jd_ut, _BODIES[planet], self.options)
        if mode is engine.EphemerisMode.MOSHIER:
            self.warnings.setdefault(
                "moshier_fallback",
                ChartWarning(
                    "moshier_fallback",
                    "Swiss Ephemeris data files unavailable for part of the period; used the "
                    "lower-precision Moshier ephemeris.",
                ),
            )
        self._cache[key] = (lon, speed)
        return lon, speed


def _step(*planets: P) -> float:
    return 0.25 if P.MOON in planets else 1.0


def exact_aspects(
    sky: Sky, a: P, b: P, t0: float, t1: float
) -> tuple[tuple[float, AspectType], ...]:
    """Every exact Ptolemaic aspect between ``a`` and ``b`` in (t0, t1], in time order."""
    if t1 <= t0:
        return ()
    step = _step(a, b)

    def sep(t: float) -> float:
        return normalize(sky(t, a)[0] - sky(t, b)[0])

    found: list[tuple[float, AspectType]] = []
    ta, sa = t0, sep(t0)
    for i in range(1, math.ceil((t1 - t0) / step) + 1):
        tb = min(t0 + i * step, t1)
        sb = sep(tb)
        for target, aspect in _TARGETS:
            ga, gb = signed_delta(sa, target), signed_delta(sb, target)
            if abs(ga) > 90.0 or abs(gb) > 90.0 or ga == 0.0:
                continue
            if (ga < 0.0) != (gb < 0.0) or gb == 0.0:

                def f(t: float, target: float = target) -> tuple[float, float]:
                    (la, va), (lb, vb) = sky(t, a), sky(t, b)
                    return signed_delta(normalize(la - lb), target), va - vb

                found.append((solve_root(f, ta, tb, ga, gb), aspect))
        ta, sa = tb, sb
    return tuple(sorted(found))


def _bisect(pred_at_a: bool, pred: object, ta: float, tb: float) -> float:
    assert callable(pred)
    for _ in range(50):
        mid = (ta + tb) / 2.0
        if pred(mid) == pred_at_a:
            ta = mid
        else:
            tb = mid
        if abs(tb - ta) < 1e-6:
            break
    return (ta + tb) / 2.0


def stations(sky: Sky, planet: P, t0: float, t1: float) -> tuple[float, ...]:
    """Times in (t0, t1] when ``planet`` turns retrograde or direct; none for the lights."""
    if planet in (P.SUN, P.MOON) or t1 <= t0:
        return ()
    out: list[float] = []
    ta, ra = t0, sky(t0, planet)[1] < 0.0
    for i in range(1, math.ceil(t1 - t0) + 1):
        tb = min(t0 + i, t1)
        rb = sky(tb, planet)[1] < 0.0
        if rb != ra:
            out.append(_bisect(ra, lambda t: sky(t, planet)[1] < 0.0, ta, tb))
        ta, ra = tb, rb
    return tuple(out)


def _sign_index(lon: float) -> int:
    return min(int(normalize(lon) // 30.0), 11)


def sign_change(sky: Sky, planet: P, t0: float, days: float) -> float:
    """The first time after ``t0`` (``days`` > 0) or before it (``days`` < 0) when ``planet``
    is in another sign than at ``t0``; ``t0 + days`` if it never is."""
    step = math.copysign(_step(planet), days)
    sign0 = _sign_index(sky(t0, planet)[0])
    ta = t0
    for i in range(1, math.ceil(abs(days) / abs(step)) + 1):
        tb = t0 + i * step if i * abs(step) < abs(days) else t0 + days
        if _sign_index(sky(tb, planet)[0]) != sign0:
            return _bisect(True, lambda t: _sign_index(sky(t, planet)[0]) == sign0, ta, tb)
        ta = tb
    return t0 + days


# --- the chart at the question ----------------------------------------------------------------


def ruler(sign: Sign, rulership: Rulership) -> P:
    return P(RULER_NAMES[rulership][sign])


def solar_condition(planet: P, lon: float, sun_lon: float) -> SolarCondition | None:
    if planet is P.SUN:
        return None
    distance = abs(signed_delta(lon, sun_lon))
    if distance <= CAZIMI:
        return SolarCondition.CAZIMI
    if distance <= COMBUST:
        return SolarCondition.COMBUST
    if distance <= UNDER_BEAMS:
        return SolarCondition.UNDER_BEAMS
    return SolarCondition.FREE


def angularity(house: int) -> Angularity:
    if house in ANGULAR:
        return Angularity.ANGULAR
    return Angularity.SUCCEDENT if house in SUCCEDENT else Angularity.CADENT


def in_via_combusta(lon: float) -> bool:
    return VIA_COMBUSTA[0] <= normalize(lon) < VIA_COMBUSTA[1]


def hour_agrees(hour_ruler: P, asc_ruler: P, asc_sign: Sign, scheme: DignityScheme) -> bool:
    """Lilly's radicality: the hour ruler is the Ascendant's ruler, one of its sign's
    triplicity rulers, or of the same nature (ADR-0081)."""
    if hour_ruler is asc_ruler:
        return True
    if hour_ruler in triplicity_rulers(scheme.triplicities, asc_sign):
        return True
    nature = _NATURES.get(asc_ruler)
    return nature is not None and nature != "mercury" and _NATURES[hour_ruler] == nature


def conditions(chart: Chart, essential: EssentialDignities) -> tuple[PlanetCondition, ...]:
    bodies = {b.point: b for b in chart.bodies}
    sun = bodies[P.SUN].position.longitude
    dignities = {d.point: d for d in essential.planets}
    out: list[PlanetCondition] = []
    for p in PLANETS:
        b = bodies[p]
        out.append(
            PlanetCondition(
                point=p,
                house=b.house,
                angularity=angularity(b.house),
                retrograde=b.retrograde,
                speed_ratio=abs(b.speed_longitude) / MEAN_SPEED[p],
                solar=solar_condition(p, b.position.longitude, sun),
                score=dignities[p].score,
                dignities=dignities[p].dignities,
            )
        )
    return tuple(out)


def _current(sky: Sky, jd: float, a: P, b: P) -> CurrentAspect | None:
    orb = (ORBS[a] + ORBS[b]) / 2.0
    config = AspectConfig(types=MAJOR_ASPECTS, orbs=dict.fromkeys(MAJOR_ASPECTS, orb))
    (la, va), (lb, vb) = sky(jd, a), sky(jd, b)
    found = find_aspects((AspectPoint("a", la, va), AspectPoint("b", lb, vb)), config)
    if not found:
        return None
    return CurrentAspect(found[0].type, found[0].orb, found[0].motion)


def _limit(sky: Sky, jd: float, planet: P, limit: PerfectionLimit) -> float:
    if limit is PerfectionLimit.NONE:
        return jd + MAX_DAYS
    return sign_change(sky, planet, jd, MAX_DAYS)


def perfection(
    sky: Sky,
    jd: float,
    a: P,
    b: P,
    limit: PerfectionLimit,
    sect: SectName = SectName.DAY,
    scheme: DignityScheme = DignityScheme(),  # noqa: B008 - frozen dataclass
) -> Perfection:
    """How ``a`` and ``b`` come together after ``jd``, if they do (ADR-0082)."""
    end = {p: _limit(sky, jd, p, limit) for p in PLANETS}
    pair_end = min(end[a], end[b])
    current = _current(sky, jd, a, b)
    direct = exact_aspects(sky, a, b, jd, pair_end)
    first = direct[0] if direct else None
    events: list[PerfectionEvent] = []
    if first is not None:
        events.append(PerfectionEvent(Outcome.PERFECTION, first[0], first[1], None))
    horizon = first[0] if first is not None else pair_end
    applying = first is not None or (
        current is not None and current.motion is AspectMotion.APPLYING
    )
    if applying:
        turns = sorted((t, p) for p in (a, b) for t in stations(sky, p, jd, horizon))
        if turns:
            events.append(PerfectionEvent(Outcome.REFRANATION, turns[0][0], None, turns[0][1]))
    speed = {p: abs(sky(jd, p)[1]) for p in PLANETS}
    others: list[P] = [p for p in PLANETS if p not in (a, b)]
    if first is not None:
        hits = [
            (hit[0], hit[1], x)
            for x in others
            if x is not P.MOON
            for s in (a, b)
            for hit in exact_aspects(sky, x, s, jd, first[0])[:1]
        ]
        if hits:
            t, aspect, by = min(hits)
            events.append(PerfectionEvent(Outcome.PROHIBITION, t, aspect, by))
    for x in others:
        if speed[x] > speed[a] and speed[x] > speed[b]:
            for left, right in ((a, b), (b, a)):
                now = _current(sky, jd, x, left)
                if now is None or now.motion is not AspectMotion.SEPARATING:
                    continue
                ahead = exact_aspects(sky, x, right, jd, min(end[x], jd + MAX_DAYS))
                if ahead:
                    events.append(PerfectionEvent(Outcome.TRANSLATION, *ahead[0], x))
                    break
        elif (
            speed[x] < speed[a]
            and speed[x] < speed[b]
            and _receives(x, sky(jd, a)[0], sect, scheme)
            and _receives(x, sky(jd, b)[0], sect, scheme)
        ):
            to_a = exact_aspects(sky, a, x, jd, end[a])
            to_b = exact_aspects(sky, b, x, jd, end[b])
            if to_a and to_b:
                last = max(to_a[0], to_b[0])
                events.append(PerfectionEvent(Outcome.COLLECTION, last[0], last[1], x))
    events.sort(key=lambda e: e.jd_ut)
    return Perfection(a, b, current, _outcome(events, first), tuple(events))


def _receives(planet: P, lon: float, sect: SectName, scheme: DignityScheme) -> bool:
    """``planet`` has an essential dignity at ``lon``: it receives a planet there."""
    return any(d in _POSITIVE for d in held(planet, lon, sect, scheme))


def _outcome(events: list[PerfectionEvent], first: tuple[float, AspectType] | None) -> Outcome:
    """The first denial before the perfection, else the perfection; without one, refranation,
    translation, collection, in that order (ADR-0082)."""
    kinds = [e.kind for e in events]
    if first is not None:
        denial = next(
            (
                e.kind
                for e in events
                if e.kind in (Outcome.REFRANATION, Outcome.PROHIBITION) and e.jd_ut < first[0]
            ),
            None,
        )
        return denial or Outcome.PERFECTION
    for kind in (Outcome.REFRANATION, Outcome.TRANSLATION, Outcome.COLLECTION):
        if kind in kinds:
            return kind
    return Outcome.NONE


def moon_course(sky: Sky, jd: float) -> MoonCourse:
    entered = sign_change(sky, P.MOON, jd, -3.0)
    leaves = sign_change(sky, P.MOON, jd, 3.0)
    before: list[MoonAspect] = []
    after: list[MoonAspect] = []
    for p in (*PLANETS[2:], P.SUN):
        for t, aspect in exact_aspects(sky, P.MOON, p, entered, leaves):
            (before if t <= jd else after).append(MoonAspect(p, aspect, t))
    last = max(before, key=lambda m: m.jd_ut) if before else None
    return MoonCourse(last, tuple(sorted(after, key=lambda m: m.jd_ut)), leaves)


def read(
    chart: Chart,
    essential: EssentialDignities,
    hour_ruler: P,
    void: VoidPeriod | None,
    quesited_house: int | None,
    limit: PerfectionLimit,
) -> tuple[Horary, tuple[ChartWarning, ...]]:
    """The horary reading of ``chart`` (ADR-0081, ADR-0082)."""
    sky = Sky(CalcOptions(zodiac=chart.settings.zodiac, ayanamsa=chart.settings.ayanamsa))
    rulership = chart.settings.rulership
    asc = next(x for x in chart.angles if x.point is P.ASCENDANT).position
    cusps = chart.houses.cusps
    planets = conditions(chart, essential)
    state = {c.point: c for c in planets}
    moon = next(b for b in chart.bodies if b.point is P.MOON).position.longitude
    asc_ruler = ruler(asc.sign, rulership)
    if asc_ruler not in state:  # a modern ruler: fall back to the traditional one
        asc_ruler = ruler(asc.sign, Rulership.TRADITIONAL)
    agrees = hour_agrees(hour_ruler, asc_ruler, asc.sign, essential.scheme)
    checks = {
        Consideration.ASC_EARLY: asc.degree_in_sign < 3.0,
        Consideration.ASC_LATE: asc.degree_in_sign >= 27.0,
        Consideration.MOON_VOID: void is not None,
        Consideration.MOON_VIA_COMBUSTA: in_via_combusta(moon),
        Consideration.SATURN_IN_FIRST: state[P.SATURN].house == 1,
        Consideration.SATURN_IN_SEVENTH: state[P.SATURN].house == 7,
        Consideration.ASC_RULER_COMBUST: state[asc_ruler].solar is SolarCondition.COMBUST,
        Consideration.HOUR_DISAGREES: not agrees,
    }
    significators = [
        Significator(Role.QUERENT, asc_ruler, 1),
        Significator(Role.CO_QUERENT, P.MOON, None),
    ]
    shared = False
    result: Perfection | None = None
    if quesited_house is not None:
        sign = cusps[quesited_house - 1].sign
        quesited = ruler(sign, rulership)
        if quesited not in state:
            quesited = ruler(sign, Rulership.TRADITIONAL)
        significators.append(Significator(Role.QUESITED, quesited, quesited_house))
        shared = quesited is asc_ruler
        first = P.MOON if shared else asc_ruler
        if first is not quesited:
            result = perfection(
                sky,
                chart.jd_ut,
                first,
                quesited,
                limit,
                chart.factors.sect.chart,
                essential.scheme,
            )
    horary = Horary(
        considerations=tuple(checks.items()),
        radical=not any(checks.values()),
        hour=HourAgreement(hour_ruler, agrees),
        planets=planets,
        significators=tuple(significators),
        shared_ruler=shared,
        perfection=result,
        moon=moon_course(sky, chart.jd_ut),
    )
    return horary, tuple(sky.warnings.values())
