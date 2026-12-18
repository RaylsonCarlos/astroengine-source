"""Midpoints, midpoint trees on a dial, and harmonic charts (ADR-0064). Pure arithmetic over
chart longitudes: no engine call."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import IntEnum
from itertools import combinations

from astroengine.domain.aspects import Aspect, AspectConfig, AspectPoint, find_aspects
from astroengine.domain.chart import ChartPoint, aspect_point
from astroengine.domain.zodiac import (
    ZodiacPosition,
    midpoint,
    normalize,
    signed_delta,
    zodiac_position,
)


class Dial(IntEnum):
    """Dial sizes (ADR-0064): 90 shows conjunction, square and opposition together."""

    D360 = 360
    D90 = 90  # default
    D45 = 45


DEFAULT_MIDPOINT_POINTS: tuple[ChartPoint, ...] = (
    ChartPoint.SUN,
    ChartPoint.MOON,
    ChartPoint.MERCURY,
    ChartPoint.VENUS,
    ChartPoint.MARS,
    ChartPoint.JUPITER,
    ChartPoint.SATURN,
    ChartPoint.URANUS,
    ChartPoint.NEPTUNE,
    ChartPoint.PLUTO,
    ChartPoint.NORTH_NODE,
    ChartPoint.ASCENDANT,
    ChartPoint.MC,
)
DEFAULT_MIDPOINT_ORB = 1.5
MIN_MIDPOINT_ORB = 0.1
MAX_MIDPOINT_ORB = 3.0
_MIRRORS = {frozenset({ChartPoint.NORTH_NODE, ChartPoint.SOUTH_NODE})}


@dataclass(frozen=True, slots=True)
class Midpoint:
    first: ChartPoint
    second: ChartPoint
    position: ZodiacPosition  # the nearer (short-arc) midpoint
    dial_position: float  # longitude modulo the dial, [0, dial)


@dataclass(frozen=True, slots=True)
class TreeContact:
    first: ChartPoint
    second: ChartPoint
    angle: float  # actual aspect from the focus to the nearer midpoint: 0, 45, 90, 135 or 180
    orb: float


@dataclass(frozen=True, slots=True)
class Tree:
    focus: ChartPoint
    contacts: tuple[TreeContact, ...]  # by orb


def calc_midpoints(
    points: Sequence[tuple[ChartPoint, float]], dial: Dial, orb: float
) -> tuple[tuple[Midpoint, ...], tuple[Tree, ...]]:
    """Every pair's nearer midpoint, in point order, and the trees of the points that have
    contacts, in point order (ADR-0064).

    A pair touches a focus when its midpoint, or the opposite point, lies within ``orb`` of the
    focus modulo the dial; on the 360° dial that leaves the conjunction with either midpoint.
    """
    if not MIN_MIDPOINT_ORB <= orb <= MAX_MIDPOINT_ORB:
        raise ValueError("midpoint orb out of range")
    size = float(dial)
    midpoints: list[Midpoint] = []
    for (a, lon_a), (b, lon_b) in combinations(points, 2):
        if frozenset({a, b}) not in _MIRRORS:
            lon = midpoint(lon_a, lon_b)
            midpoints.append(Midpoint(a, b, zodiac_position(lon), lon % size))
    period = min(size, 180.0)  # the opposite midpoint counts too
    trees: list[Tree] = []
    for focus, lon in points:
        found: list[TreeContact] = []
        for m in midpoints:
            if focus in (m.first, m.second):
                continue
            rest = (lon - m.position.longitude) % period
            deviation = min(rest, period - rest)
            if deviation <= orb:
                separation = abs(signed_delta(lon, m.position.longitude))
                found.append(
                    TreeContact(m.first, m.second, round(separation / 45.0) * 45.0, deviation)
                )
        if found:
            trees.append(Tree(focus, tuple(sorted(found, key=lambda c: c.orb))))
    return tuple(midpoints), tuple(trees)


# --- harmonics -----------------------------------------------------------------------------

MIN_HARMONIC = 1
MAX_HARMONIC = 180
HARMONIC_ORB = 2.0  # default orb in the harmonic chart (ADR-0064)


@dataclass(frozen=True, slots=True)
class HarmonicPoint:
    point: ChartPoint
    position: ZodiacPosition


def harmonic_longitude(longitude: float, harmonic: int) -> float:
    return normalize(longitude * harmonic)


def calc_harmonic(
    points: Sequence[tuple[ChartPoint, float]],
    harmonic: int,
    config: AspectConfig,
    *,
    aspecting: frozenset[ChartPoint] | None = None,
) -> tuple[tuple[HarmonicPoint, ...], tuple[Aspect, ...]]:
    """Harmonic positions of ``points`` and the aspects between them (ADR-0064).

    ``aspecting`` limits the points that take part in aspects (no mirror points); default all.
    """
    if not MIN_HARMONIC <= harmonic <= MAX_HARMONIC:
        raise ValueError("harmonic out of range")
    placed = tuple(
        HarmonicPoint(p, zodiac_position(harmonic_longitude(lon, harmonic))) for p, lon in points
    )
    found: list[AspectPoint] = [
        aspect_point(h.point, h.position.longitude, 0.0)
        for h in placed
        if aspecting is None or h.point in aspecting
    ]
    return placed, find_aspects(found, config)
