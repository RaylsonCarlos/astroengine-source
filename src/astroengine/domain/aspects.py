"""Aspects between chart points (ADR-0005, ADR-0006, ADR-0018)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import combinations
from types import MappingProxyType


class AspectClass(StrEnum):
    MAJOR = "major"
    MINOR = "minor"


class AspectType(StrEnum):
    CONJUNCTION = "conjunction"
    OPPOSITION = "opposition"
    TRINE = "trine"
    SQUARE = "square"
    SEXTILE = "sextile"
    QUINCUNX = "quincunx"
    SEMISEXTILE = "semisextile"
    SEMISQUARE = "semisquare"
    SESQUIQUADRATE = "sesquiquadrate"
    QUINTILE = "quintile"
    BIQUINTILE = "biquintile"

    @property
    def angle(self) -> float:
        return _ANGLES[self]

    @property
    def aspect_class(self) -> AspectClass:
        return AspectClass.MAJOR if self in _MAJOR else AspectClass.MINOR

    @property
    def default_orb(self) -> float:
        return DEFAULT_ORBS[self]


_ANGLES: dict[AspectType, float] = {
    AspectType.CONJUNCTION: 0.0,
    AspectType.OPPOSITION: 180.0,
    AspectType.TRINE: 120.0,
    AspectType.SQUARE: 90.0,
    AspectType.SEXTILE: 60.0,
    AspectType.QUINCUNX: 150.0,
    AspectType.SEMISEXTILE: 30.0,
    AspectType.SEMISQUARE: 45.0,
    AspectType.SESQUIQUADRATE: 135.0,
    AspectType.QUINTILE: 72.0,
    AspectType.BIQUINTILE: 144.0,
}
_MAJOR = frozenset(
    {
        AspectType.CONJUNCTION,
        AspectType.OPPOSITION,
        AspectType.TRINE,
        AspectType.SQUARE,
        AspectType.SEXTILE,
    }
)
MAJOR_ASPECTS: tuple[AspectType, ...] = tuple(t for t in AspectType if t in _MAJOR)

# ADR-0006. Changing any of these is a breaking change for /v1.
DEFAULT_ORBS: Mapping[AspectType, float] = MappingProxyType(
    {
        AspectType.CONJUNCTION: 8.0,
        AspectType.OPPOSITION: 8.0,
        AspectType.TRINE: 8.0,
        AspectType.SQUARE: 7.0,
        AspectType.SEXTILE: 6.0,
        AspectType.QUINCUNX: 3.0,
        AspectType.SEMISEXTILE: 2.0,
        AspectType.SEMISQUARE: 2.0,
        AspectType.SESQUIQUADRATE: 2.0,
        AspectType.QUINTILE: 2.0,
        AspectType.BIQUINTILE: 2.0,
    }
)


class AspectMotion(StrEnum):
    APPLYING = "applying"  # the deviation from the exact angle is shrinking
    SEPARATING = "separating"  # it is growing (or the aspect is exact right now)
    STATIONARY = "stationary"  # both points move at the same speed: the deviation is constant


@dataclass(frozen=True, slots=True)
class AspectConfig:
    """Which aspects to look for and how wide.

    ``orbs`` holds the orb of every aspect in ``types``. ``luminary_orb_bonus`` widens the orb of
    any aspect involving a luminary point (ADR-0018; 0 by default).
    """

    types: tuple[AspectType, ...] = tuple(AspectType)
    orbs: Mapping[AspectType, float] = DEFAULT_ORBS
    luminary_orb_bonus: float = 0.0

    def __post_init__(self) -> None:
        missing = [t.value for t in self.types if t not in self.orbs]
        if missing:
            raise ValueError(f"no orb for: {', '.join(missing)}")
        if any(self.orbs[t] < 0 for t in self.types) or self.luminary_orb_bonus < 0:
            raise ValueError("orbs must not be negative")


@dataclass(frozen=True, slots=True)
class AspectPoint:
    name: str
    longitude: float
    speed: float  # degrees/day in longitude
    luminary: bool = False


@dataclass(frozen=True, slots=True)
class Aspect:
    first: str
    second: str
    type: AspectType
    separation: float  # actual angular distance, [0, 180]
    orb: float  # |separation - type.angle|
    motion: AspectMotion


def find_aspects(points: Sequence[AspectPoint], config: AspectConfig) -> tuple[Aspect, ...]:
    """Every pair of ``points`` within orb of some configured aspect, in input pair order.

    When orbs overlap so that a pair qualifies for several aspects, only the tightest one counts.
    """
    found = (_aspect(a, b, config) for a, b in combinations(points, 2))
    return tuple(a for a in found if a is not None)


def _aspect(a: AspectPoint, b: AspectPoint, config: AspectConfig) -> Aspect | None:
    """The tightest configured aspect between ``a`` and ``b``, if any is within orb."""
    delta = _signed_delta(a.longitude, b.longitude)
    separation = abs(delta)
    bonus = config.luminary_orb_bonus if a.luminary or b.luminary else 0.0
    best: tuple[float, AspectType] | None = None
    for kind in config.types:
        orb = abs(separation - kind.angle)
        if orb <= config.orbs[kind] + bonus and (best is None or orb < best[0]):
            best = (orb, kind)
    if best is None:
        return None
    orb, kind = best
    return Aspect(a.name, b.name, kind, separation, orb, _motion(delta, kind.angle, a, b))


def _signed_delta(lon_a: float, lon_b: float) -> float:
    """``lon_a - lon_b`` wrapped to (-180, 180]."""
    d = (lon_a - lon_b) % 360.0
    return d - 360.0 if d > 180.0 else d


def _motion(delta: float, angle: float, a: AspectPoint, b: AspectPoint) -> AspectMotion:
    """Applying iff the deviation ``|separation - angle|`` is decreasing.

    ``separation = |delta|``, so its rate is ``sign(delta) * (speed_a - speed_b)``. At
    ``delta == 0`` (exact conjunction) the separation can only grow.
    """
    relative = a.speed - b.speed
    if relative == 0.0:
        return AspectMotion.STATIONARY
    rate = relative if delta > 0 else -relative if delta < 0 else abs(relative)
    deviation = abs(delta) - angle
    return AspectMotion.APPLYING if deviation * rate < 0 else AspectMotion.SEPARATING


def find_cross_aspects(
    first: Sequence[AspectPoint], second: Sequence[AspectPoint], config: AspectConfig
) -> tuple[Aspect, ...]:
    """Every ordered pair (a from ``first``, b from ``second``) within orb (ADR-0034).

    Same rules as ``find_aspects``; pairs with the same name count (transiting Sun to natal Sun).
    ``Aspect.first`` names the point of ``first``. Reported in ``first`` order, then ``second``.
    """
    found: list[Aspect] = []
    for a in first:
        for b in second:
            aspect = _aspect(a, b, config)
            if aspect is not None:
                found.append(aspect)
    return tuple(found)


# --- declination aspects (ADR-0059) ----------------------------------------------------------


class DeclinationType(StrEnum):
    PARALLEL = "parallel"  # same declination, same hemisphere
    CONTRAPARALLEL = "contraparallel"  # same value, opposite hemispheres


DEFAULT_DECLINATION_ORB = 1.0
MIN_DECLINATION_ORB = 0.1
MAX_DECLINATION_ORB = 2.0


@dataclass(frozen=True, slots=True)
class DeclinationPoint:
    name: str
    declination: float


@dataclass(frozen=True, slots=True)
class DeclinationAspect:
    first: str
    second: str
    type: DeclinationType
    orb: float  # |d1 - d2| (parallel) or |d1 + d2| (contraparallel)


def _declination_aspect(
    a: DeclinationPoint,
    b: DeclinationPoint,
    types: tuple[DeclinationType, ...],
    orb: float,
) -> DeclinationAspect | None:
    """The tightest of ``types`` within ``orb``; near the equator both can qualify."""
    best: tuple[float, DeclinationType] | None = None
    for kind in types:
        if kind is DeclinationType.PARALLEL:
            dev = abs(a.declination - b.declination)
        else:
            dev = abs(a.declination + b.declination)
        if dev <= orb and (best is None or dev < best[0]):
            best = (dev, kind)
    if best is None:
        return None
    return DeclinationAspect(a.name, b.name, best[1], best[0])


def find_declination_aspects(
    points: Sequence[DeclinationPoint], types: tuple[DeclinationType, ...], orb: float
) -> tuple[DeclinationAspect, ...]:
    """Every pair of ``points`` within ``orb`` of a parallel or contraparallel, in pair order."""
    if not types:
        return ()
    found = (_declination_aspect(a, b, types, orb) for a, b in combinations(points, 2))
    return tuple(a for a in found if a is not None)


def find_cross_declination_aspects(
    first: Sequence[DeclinationPoint],
    second: Sequence[DeclinationPoint],
    types: tuple[DeclinationType, ...],
    orb: float,
) -> tuple[DeclinationAspect, ...]:
    """As ``find_declination_aspects`` for ordered pairs across two charts (synastry)."""
    if not types:
        return ()
    found = (_declination_aspect(a, b, types, orb) for a in first for b in second)
    return tuple(a for a in found if a is not None)
