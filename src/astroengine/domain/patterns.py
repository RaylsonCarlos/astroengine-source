"""Aspect patterns: configurations of three or more points (ADR-0068).

Patterns are built only from the chart's own aspects (the requested types and orbs, after the
asteroid rule), so the response's aspect list is exactly what they are made of.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations

from astroengine.domain.aspects import Aspect, AspectType
from astroengine.domain.zodiac import Sign


class PatternType(StrEnum):
    """In response order (ADR-0068)."""

    GRAND_TRINE = "grand_trine"
    T_SQUARE = "t_square"
    GRAND_CROSS = "grand_cross"
    YOD = "yod"
    KITE = "kite"
    MYSTIC_RECTANGLE = "mystic_rectangle"
    GRAND_SEXTILE = "grand_sextile"
    STELLIUM = "stellium"


class PatternPoints(StrEnum):
    PLANETS = "planets"  # default: Sun to Pluto
    EXTENDED = "extended"  # every aspect point but the asteroids


class StelliumBasis(StrEnum):
    SIGN = "sign"
    HOUSE = "house"


DEFAULT_STELLIUM_MIN = 3
MIN_STELLIUM_MIN = 3
MAX_STELLIUM_MIN = 5


@dataclass(frozen=True, slots=True)
class PatternSettings:
    # Off unless requested: /v1/chart, composite and the natal reading turn every type on by
    # default (ADR-0068); other techniques never compute patterns.
    types: tuple[PatternType, ...] = ()
    points: PatternPoints = PatternPoints.PLANETS
    stellium_min: int = DEFAULT_STELLIUM_MIN

    def __post_init__(self) -> None:
        if not MIN_STELLIUM_MIN <= self.stellium_min <= MAX_STELLIUM_MIN:
            raise ValueError(f"stellium_min out of range: {self.stellium_min}")


@dataclass(frozen=True, slots=True)
class PatternPoint:
    """A chart point as the pattern search sees it; callers pass them in chart order."""

    name: str
    sign: Sign
    house: int
    planet: bool  # Sun to Pluto
    extended: bool  # may take part under PatternPoints.EXTENDED (no asteroids, no mirrors)


@dataclass(frozen=True, slots=True)
class AspectPattern:
    type: PatternType
    points: tuple[str, ...]  # chart order
    apex: str | None = None
    max_orb: float | None = None  # widest orb among its aspects; None for a stellium
    basis: StelliumBasis | None = None  # stellium only, with sign or house
    sign: Sign | None = None
    house: int | None = None


_A = AspectType
# Required aspect counts among the members of the fixed-size patterns (every pair aspected).
_SHAPES: dict[PatternType, dict[AspectType, int]] = {
    PatternType.GRAND_TRINE: {_A.TRINE: 3},
    PatternType.GRAND_CROSS: {_A.OPPOSITION: 2, _A.SQUARE: 4},
    PatternType.MYSTIC_RECTANGLE: {_A.OPPOSITION: 2, _A.TRINE: 2, _A.SEXTILE: 2},
    PatternType.GRAND_SEXTILE: {_A.SEXTILE: 6, _A.TRINE: 6, _A.OPPOSITION: 3},
}
_SIZES = {
    PatternType.GRAND_TRINE: 3,
    PatternType.GRAND_CROSS: 4,
    PatternType.MYSTIC_RECTANGLE: 4,
    PatternType.GRAND_SEXTILE: 6,
}
# ADR-0068: a pattern of the key type is omitted when it lies inside a listed pattern of a value.
_CONTAINERS: dict[PatternType, tuple[PatternType, ...]] = {
    PatternType.T_SQUARE: (PatternType.GRAND_CROSS,),
    PatternType.GRAND_TRINE: (PatternType.KITE, PatternType.GRAND_SEXTILE),
    PatternType.KITE: (PatternType.GRAND_SEXTILE,),
    PatternType.MYSTIC_RECTANGLE: (PatternType.GRAND_SEXTILE,),
}


def find_patterns(
    points: Sequence[PatternPoint], aspects: Iterable[Aspect], settings: PatternSettings
) -> tuple[AspectPattern, ...]:
    """Every selected pattern among ``points``, contained ones omitted, in ADR-0068 order:
    by pattern type, then by the chart order of the points (sign stellia before house ones)."""
    if not settings.types:
        return ()
    extended = settings.points is PatternPoints.EXTENDED
    position = {p.name: i for i, p in enumerate(points)}
    members = [p for p in points if (p.extended if extended else p.planet)]
    index = {p.name: i for i, p in enumerate(members)}
    pairs: dict[frozenset[int], Aspect] = {}
    for a in aspects:
        if a.first in index and a.second in index:
            pairs[frozenset((index[a.first], index[a.second]))] = a
    found = _geometric(len(members), pairs)

    selected = set(settings.types)
    ranked: list[tuple[int, tuple[int, ...], int, AspectPattern]] = []
    for rank, kind in enumerate(PatternType):
        if kind not in selected:
            continue
        if kind is PatternType.STELLIUM:
            for s in _stellia(points, settings.stellium_min):
                order = tuple(position[n] for n in s.points)
                ranked.append((rank, order, 0 if s.basis is StelliumBasis.SIGN else 1, s))
            continue
        containers = [
            set(c) for t in _CONTAINERS.get(kind, ()) if t in selected for c, _ in found[t]
        ]
        for key, apex in found[kind]:
            if any(set(key) <= c for c in containers):
                continue
            names = tuple(members[i].name for i in key)
            pattern = AspectPattern(
                kind,
                names,
                apex=None if apex is None else members[apex].name,
                max_orb=max(pairs[frozenset(p)].orb for p in combinations(key, 2)),
            )
            ranked.append((rank, tuple(position[n] for n in names), 0, pattern))
    return tuple(r[-1] for r in sorted(ranked, key=lambda r: r[:3]))


_Found = list[tuple[tuple[int, ...], int | None]]  # member indices (sorted), apex index


def _geometric(n: int, pairs: Mapping[frozenset[int], Aspect]) -> dict[PatternType, _Found]:
    def kind(i: int, j: int) -> AspectType | None:
        a = pairs.get(frozenset((i, j)))
        return None if a is None else a.type

    found: dict[PatternType, _Found] = {t: [] for t in PatternType}
    degree: list[dict[AspectType, int]] = [{} for _ in range(n)]
    for pair, a in pairs.items():
        for i in pair:
            degree[i][a.type] = degree[i].get(a.type, 0) + 1
    for t, shape in _SHAPES.items():
        # Each member of a fixed-size pattern has the same aspects inside it (2·count/size of
        # each type): points without that many partners cannot take part.
        size = _SIZES[t]
        need = {k: 2 * c // size for k, c in shape.items()}
        eligible = [i for i in range(n) if all(degree[i].get(k, 0) >= c for k, c in need.items())]
        for combo in combinations(eligible, size):
            counts: dict[AspectType, int] = {}
            for i, j in combinations(combo, 2):
                k = kind(i, j)
                if k is None:
                    break
                counts[k] = counts.get(k, 0) + 1
            else:
                if counts == shape:
                    found[t].append((combo, None))

    # Patterns with an apex: a base pair and a third point aspecting both in the same way.
    for t, base, legs in (
        (PatternType.T_SQUARE, AspectType.OPPOSITION, AspectType.SQUARE),
        (PatternType.YOD, AspectType.SEXTILE, AspectType.QUINCUNX),
    ):
        for i, j in combinations(range(n), 2):
            if kind(i, j) is not base:
                continue
            for c in range(n):
                if c not in (i, j) and kind(i, c) is legs and kind(j, c) is legs:
                    found[t].append((tuple(sorted((i, j, c))), c))

    # Kite: a grand trine plus a point opposite one vertex and sextile to the other two.
    for trine, _ in found[PatternType.GRAND_TRINE]:
        for d in range(n):
            if d in trine:
                continue
            for v in trine:
                others = [x for x in trine if x != v]
                if kind(d, v) is AspectType.OPPOSITION and all(
                    kind(d, x) is AspectType.SEXTILE for x in others
                ):
                    found[PatternType.KITE].append((tuple(sorted((*trine, d))), v))
    return found


def _stellia(points: Sequence[PatternPoint], minimum: int) -> list[AspectPattern]:
    """At least ``minimum`` planets in one sign, then in one house (ADR-0068)."""
    planets = [p for p in points if p.planet]
    out: list[AspectPattern] = []
    by_sign: dict[Sign, list[str]] = {}
    by_house: dict[int, list[str]] = {}
    for p in planets:
        by_sign.setdefault(p.sign, []).append(p.name)
        by_house.setdefault(p.house, []).append(p.name)
    for sign, names in by_sign.items():
        if len(names) >= minimum:
            out.append(
                AspectPattern(
                    PatternType.STELLIUM, tuple(names), basis=StelliumBasis.SIGN, sign=sign
                )
            )
    for house, names in by_house.items():
        if len(names) >= minimum:
            out.append(
                AspectPattern(
                    PatternType.STELLIUM, tuple(names), basis=StelliumBasis.HOUSE, house=house
                )
            )
    return out
