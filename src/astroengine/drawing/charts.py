"""Domain results to wheels (ADR-0049): which points, houses and aspect lines each drawing has."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Protocol

from astroengine.domain import (
    AngleResult,
    Aspect,
    ChartPoint,
    Factors,
    HousesResult,
    LotName,
    ZodiacPosition,
)
from astroengine.drawing.glyphs import Marker
from astroengine.drawing.wheel import Line, Placed, Wheel

# Fixed pt-BR titles (the SVG never contains text from the request).
TITLES = {
    "chart": "Mapa natal",
    "composite": "Mapa composto",
    "davison": "Mapa Davison",
    "solar_return": "Revolução solar",
    "lunar_return": "Revolução lunar",
    "half_solar_return": "Meia revolução solar",  # ADR-0070
    "half_lunar_return": "Meia revolução lunar",
    "mercury_return": "Revolução de Mercúrio",
    "venus_return": "Revolução de Vênus",
    "mars_return": "Revolução de Marte",
    "jupiter_return": "Revolução de Júpiter",
    "saturn_return": "Revolução de Saturno",
    "uranus_return": "Revolução de Urano",
    "transits": "Trânsitos sobre o mapa natal",
    "progressions": "Progressões sobre o mapa natal",
    "solar_arc": "Direções por arco solar sobre o mapa natal",
    "synastry": "Sinastria",
}
_OUTER_ANGLES = (ChartPoint.ASCENDANT, ChartPoint.MC)


class Body(Protocol):
    @property
    def point(self) -> ChartPoint: ...
    @property
    def position(self) -> ZodiacPosition: ...


def _house(b: Body) -> int | None:
    for name in ("house", "natal_house"):
        value = getattr(b, name, None)
        if isinstance(value, int):
            return value
    return None


def placed(bodies: Iterable[Body]) -> tuple[Placed, ...]:
    return tuple(
        Placed(
            b.point,
            b.position.longitude,
            bool(getattr(b, "retrograde", False)),
            _house(b),
        )
        for b in bodies
    )


def markers(factors: Factors) -> tuple[Placed, ...]:
    """The Part of Fortune and the Vertex of a chart (ADR-0051)."""
    fortune = next(lot for lot in factors.lots if lot.name is LotName.FORTUNE)
    return (
        Placed(Marker.FORTUNE, fortune.position.longitude, house=fortune.house),
        Placed(Marker.VERTEX, factors.vertex.position.longitude, house=factors.vertex.house),
    )


def _angle(angles: Sequence[AngleResult], point: ChartPoint) -> float:
    return next(a.position.longitude for a in angles if a.point is point)


def _lines(
    aspects: Iterable[Aspect],
    first: dict[ChartPoint, float],
    second: dict[ChartPoint, float],
    draw: bool,
) -> tuple[Line, ...]:
    if not draw:
        return ()
    out: list[Line] = []
    for a in aspects:
        p, q = ChartPoint(a.first), ChartPoint(a.second)
        if p in first and q in second:
            out.append(Line(p, first[p], q, second[q], a.type))
    return tuple(out)


def _longitudes(points: Iterable[Placed], angles: Sequence[AngleResult]) -> dict[ChartPoint, float]:
    lons = {p.point: p.longitude for p in points if isinstance(p.point, ChartPoint)}
    lons |= {a.point: a.position.longitude for a in angles if a.point in _OUTER_ANGLES}
    return lons


def single(
    title: str,
    bodies: Iterable[Body],
    angles: Sequence[AngleResult],
    houses: HousesResult,
    aspects: Iterable[Aspect],
    draw_aspects: bool,
    factors: Factors,
) -> Wheel:
    """A chart on its own: natal, composite, Davison or return, with its Part of Fortune and
    Vertex (ADR-0051)."""
    points = placed(bodies)
    lons = _longitudes(points, angles)
    return Wheel(
        title=title,
        cusps=tuple(c.longitude for c in houses.cusps),
        ascendant=_angle(angles, ChartPoint.ASCENDANT),
        mc=_angle(angles, ChartPoint.MC),
        inner=points + markers(factors),
        lines=_lines(aspects, lons, lons, draw_aspects),
    )


def biwheel(
    title: str,
    inner_bodies: Iterable[Body],
    inner_angles: Sequence[AngleResult],
    houses: HousesResult,
    outer_bodies: Iterable[Body],
    outer_angles: Sequence[AngleResult],
    aspects: Iterable[Aspect],
    first_is_outer: bool,
    draw_aspects: bool,
    factors: Factors,
) -> Wheel:
    """The inner chart with its houses and axes, the other chart's points (and Ascendant and MC,
    when it has them) on the outer ring. ``first_is_outer``: each aspect's first point belongs to
    the outer chart (transits, progressions) rather than the inner one (synastry). The inner
    chart's Part of Fortune and Vertex (``factors``) are drawn with its points."""
    inner = placed(inner_bodies)
    outer = placed(outer_bodies) + tuple(
        Placed(a.point, a.position.longitude) for a in outer_angles if a.point in _OUTER_ANGLES
    )
    inner_lons, outer_lons = _longitudes(inner, inner_angles), _longitudes(outer, outer_angles)
    first, second = (outer_lons, inner_lons) if first_is_outer else (inner_lons, outer_lons)
    return Wheel(
        title=title,
        cusps=tuple(c.longitude for c in houses.cusps),
        ascendant=_angle(inner_angles, ChartPoint.ASCENDANT),
        mc=_angle(inner_angles, ChartPoint.MC),
        inner=inner + markers(factors),
        outer=outer,
        lines=_lines(aspects, first, second, draw_aspects),
    )
