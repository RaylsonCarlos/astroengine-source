"""Single wheel and bi-wheel as SVG text (ADR-0049). Standard library only; the same input always
gives the same bytes (coordinates rounded to 0.01)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from astroengine.domain import AspectClass, AspectType, ChartPoint, Sign
from astroengine.drawing.glyphs import (
    AXIS_LABELS,
    POINT_GLYPHS,
    POINT_LABELS,
    POINT_NAMES,
    SIGN_GLYPHS,
    SIGN_NAMES,
    Marker,
    Point,
)

# Every drawable point, in legend and <defs> order.
ALL_POINTS: tuple[Point, ...] = (*ChartPoint, *Marker)

VIEW = 1000.0
CENTER = VIEW / 2
MIN_SIZE, MAX_SIZE, DEFAULT_SIZE = 300, 2000, 800
LEGEND_WIDTH = 400.0  # extra viewBox width on the right when the legend is drawn (ADR-0054)


class Theme(StrEnum):
    LIGHT = "light"  # default (ADR-0049)
    DARK = "dark"


@dataclass(frozen=True, slots=True)
class Placed:
    """A point to draw: its exact longitude, and what the data attributes report."""

    point: Point
    longitude: float
    retrograde: bool = False
    house: int | None = None


@dataclass(frozen=True, slots=True)
class Line:
    """An aspect line between two longitudes on the aspect circle."""

    first: ChartPoint
    first_longitude: float
    second: ChartPoint
    second_longitude: float
    aspect: AspectType


@dataclass(frozen=True, slots=True)
class Wheel:
    """What to draw. Houses and axes are those of the inner chart; ``outer`` makes a bi-wheel."""

    title: str
    cusps: tuple[float, ...]  # the 12 cusp longitudes, house 1 first
    ascendant: float
    mc: float
    inner: tuple[Placed, ...]
    outer: tuple[Placed, ...] | None = None
    lines: tuple[Line, ...] = ()


@dataclass(frozen=True, slots=True)
class _Ring:
    edge: float  # the circle the point ticks start from
    glyph: float
    degree: float
    minute: float
    retro: float
    scale: float  # glyph scale (glyphs are drawn in a 20-unit box)
    font: float  # degree font size; minutes and R are smaller
    gap: float  # minimum angular distance between glyphs, degrees


@dataclass(frozen=True, slots=True)
class _Layout:
    zodiac_outer: float
    zodiac_inner: float
    sign_glyph: float
    sign_scale: float
    rings: tuple[_Ring, ...]  # inner chart first
    house_outer: float
    house_number: float
    aspect: float


_SINGLE = _Layout(
    zodiac_outer=460,
    zodiac_inner=400,
    sign_glyph=430,
    sign_scale=1.25,
    rings=(_Ring(400, 366, 330, 308, 288, 1.3, 17, 6.5),),
    house_outer=280,
    house_number=262,
    aspect=245,
)
_BIWHEEL = _Layout(
    zodiac_outer=460,
    zodiac_inner=410,
    sign_glyph=435,
    sign_scale=1.05,
    rings=(
        _Ring(305, 282, 257, 240, 225, 1.0, 13, 7.5),
        _Ring(410, 386, 359, 341, 325, 1.1, 14, 6.0),
    ),
    house_outer=210,
    house_number=194,
    aspect=178,
)
_ELEMENTS = ("fire", "earth", "air", "water")
_FAMILY = {
    AspectType.CONJUNCTION: "conjunction",
    AspectType.SEXTILE: "flowing",
    AspectType.TRINE: "flowing",
    AspectType.SQUARE: "tense",
    AspectType.OPPOSITION: "tense",
}
_PALETTES = {
    Theme.LIGHT: {
        "bg": "#ffffff",
        "ink": "#222222",
        "muted": "#8a8a8a",
        "faint": "#e4e4e4",
        "ring": "#f6f4ef",
        "fire": "#c0392b",
        "earth": "#3d7a3a",
        "air": "#b7860b",
        "water": "#2a63a8",
        "conjunction": "#7a4fa3",
        "flowing": "#2a63a8",
        "tense": "#c0392b",
        "minor": "#8a8a8a",
        "outer": "#a0522d",
    },
    Theme.DARK: {
        "bg": "#16181d",
        "ink": "#e8e6e1",
        "muted": "#9a9a9a",
        "faint": "#33363d",
        "ring": "#1e2127",
        "fire": "#ef7564",
        "earth": "#7dc278",
        "air": "#e8c15a",
        "water": "#6fa8ec",
        "conjunction": "#b98ce0",
        "flowing": "#6fa8ec",
        "tense": "#ef7564",
        "minor": "#9a9a9a",
        "outer": "#e0a070",
    },
}


def _f(x: float) -> str:
    """A coordinate rounded to 0.01, without trailing zeros or negative zero."""
    return f"{round(x, 2) + 0.0:g}"


def element_of(sign: Sign) -> str:
    return _ELEMENTS[list(Sign).index(sign) % 4]


def sign_of(longitude: float) -> Sign:
    return list(Sign)[int((longitude % 360.0) // 30) % 12]


def spread(longitudes: Sequence[float], gap: float) -> list[float]:
    """Display longitudes at least ``gap`` degrees apart around the circle, each cluster of
    crowded points centred on the mean of its exact longitudes. Returned in input order."""
    n = len(longitudes)
    if n < 2:
        return [x % 360.0 for x in longitudes]
    gap = min(gap, 360.0 / n)
    order = sorted(range(n), key=lambda i: longitudes[i] % 360.0)
    sorted_lons = [longitudes[i] % 360.0 for i in order]
    # Cut the circle at the widest empty arc so that crowded points stay together.
    gaps = [(sorted_lons[(k + 1) % n] - sorted_lons[k]) % 360.0 for k in range(n)]
    cut = max(range(n), key=lambda k: (gaps[k], -k))
    start = (cut + 1) % n
    seq = [(order[(start + k) % n], sorted_lons[(start + k) % n]) for k in range(n)]
    base = seq[0][1]
    clusters: list[list[tuple[int, float]]] = [[(i, (lon - base) % 360.0)] for i, lon in seq]

    def bounds(c: list[tuple[int, float]]) -> tuple[float, float]:
        mean = sum(lon for _, lon in c) / len(c)
        half = (len(c) - 1) * gap / 2.0
        return mean - half, mean + half

    merged = True
    while merged:
        merged = False
        for k in range(len(clusters) - 1):
            if bounds(clusters[k])[1] + gap > bounds(clusters[k + 1])[0] + 1e-9:
                clusters[k : k + 2] = [clusters[k] + clusters[k + 1]]
                merged = True
                break
        if not merged and len(clusters) > 1:
            first, last = bounds(clusters[0]), bounds(clusters[-1])
            if last[1] + gap > first[0] + 360.0 + 1e-9:  # crowded across the cut
                clusters[-1] = clusters[-1] + [(i, lon + 360.0) for i, lon in clusters[0]]
                clusters.pop(0)
                merged = True
    out = [0.0] * n
    for c in clusters:
        low, _ = bounds(c)
        for k, (i, _) in enumerate(c):
            out[i] = (base + low + k * gap) % 360.0
    return out


class _Canvas:
    def __init__(self, wheel: Wheel, layout: _Layout) -> None:
        self.wheel = wheel
        self.layout = layout
        self.parts: list[str] = []

    def xy(self, longitude: float, r: float) -> tuple[str, str]:
        theta = math.radians(180.0 + longitude - self.wheel.ascendant)
        return _f(CENTER + r * math.cos(theta)), _f(CENTER - r * math.sin(theta))

    def add(self, text: str) -> None:
        self.parts.append(text)

    def line(self, lon_a: float, r_a: float, lon_b: float, r_b: float, cls: str) -> str:
        (x1, y1), (x2, y2) = self.xy(lon_a, r_a), self.xy(lon_b, r_b)
        return f'<line class="{cls}" x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>'

    def glyph(self, ref: str, longitude: float, r: float, scale: float, cls: str) -> str:
        x, y = self.xy(longitude, r)
        return (
            f'<use class="ae-glyph {cls}" href="#ae-{ref}" '
            f'transform="translate({x} {y}) scale({_f(scale)})"/>'
        )

    def text(self, value: str, longitude: float, r: float, size: float, cls: str) -> str:
        x, y = self.xy(longitude, r)
        return f'<text class="{cls}" x="{x}" y="{y}" font-size="{_f(size)}">{value}</text>'


def render(
    wheel: Wheel, theme: Theme = Theme.LIGHT, size: int = DEFAULT_SIZE, legend: bool = True
) -> str:
    """The SVG document. ``size`` is the height in pixels; with the legend the image is 1.4 times
    as wide (ADR-0054), without it square, as in ADR-0049."""
    layout = _SINGLE if wheel.outer is None else _BIWHEEL
    c = _Canvas(wheel, layout)
    width = VIEW + LEGEND_WIDTH if legend else VIEW
    pixels = round(size * width / VIEW)
    c.add(
        f'<svg xmlns="http://www.w3.org/2000/svg" class="ae-wheel ae-{theme.value}" '
        f'width="{pixels}" height="{size}" viewBox="0 0 {width:g} {VIEW:g}" role="img">'
    )
    c.add(f"<title>{wheel.title}</title>")
    c.add(_style(theme, legend))
    c.add(_defs(wheel))
    c.add(f'<rect class="ae-bg" width="{width:g}" height="{VIEW:g}"/>')
    _zodiac(c)
    _houses(c)
    _aspects(c)
    _points(c, wheel.inner, layout.rings[0], "inner")
    if wheel.outer is not None:
        _points(c, wheel.outer, layout.rings[1], "outer")
    if legend:
        _legend(c)
    c.add("</svg>")
    return "".join(c.parts)


def _style(theme: Theme, legend: bool = False) -> str:
    p = _PALETTES[theme]
    root = f".ae-{theme.value}"
    rules = [
        f"{root} .ae-bg{{fill:{p['bg']}}}",
        f"{root} .ae-band{{fill:{p['ring']};stroke:{p['ink']};stroke-width:1.2}}",
        f"{root} .ae-circle{{fill:none;stroke:{p['ink']};stroke-width:1}}",
        f"{root} .ae-tick,{root} .ae-sign-edge{{stroke:{p['muted']};stroke-width:0.8}}",
        f"{root} .ae-sector{{fill:transparent}}",
        f"{root} .ae-cusp{{stroke:{p['muted']};stroke-width:0.8}}",
        f"{root} .ae-axis{{stroke:{p['ink']};stroke-width:2}}",
        f"{root} .ae-glyph{{fill:none;stroke:{p['ink']};stroke-width:1.5;"
        "stroke-linecap:round;stroke-linejoin:round}",
        f"{root} text{{fill:{p['ink']};font-family:sans-serif;text-anchor:middle;"
        "dominant-baseline:central}",
        f"{root} .ae-house-number{{fill:{p['muted']}}}",
        f"{root} .ae-pointer{{stroke:{p['muted']};stroke-width:0.6}}",
        f"{root} .ae-mark{{stroke:{p['ink']};stroke-width:1.4}}",
        f"{root} .ae-outer .ae-glyph{{stroke:{p['outer']}}}",
        f"{root} .ae-outer text{{fill:{p['outer']}}}",
        f"{root} .ae-outer .ae-mark{{stroke:{p['outer']}}}",
        f"{root} .ae-aspect{{stroke-width:1.1;opacity:0.85}}",
        f"{root} .ae-minor{{stroke-dasharray:5 4}}",
    ]
    rules += [f"{root} .ae-glyph.ae-{e}{{stroke:{p[e]}}}" for e in _ELEMENTS]
    rules += [
        f"{root} .ae-aspect.ae-{k}{{stroke:{p[k]}}}"
        for k in ("conjunction", "flowing", "tense", "minor")
    ]
    if legend:
        rules += [
            f"{root} .ae-legend text{{text-anchor:start}}",
            f"{root} .ae-legend .ae-label{{text-anchor:middle}}",
            f"{root} .ae-legend-heading{{font-weight:bold}}",
            f"{root} .ae-legend-column{{fill:{p['muted']}}}",
            f"{root} .ae-legend-rule{{stroke:{p['faint']};stroke-width:1}}",
        ]
    return "<style>" + "".join(rules) + "</style>"


def _defs(wheel: Wheel) -> str:
    points = {p.point for p in wheel.inner} | {p.point for p in wheel.outer or ()}
    paths = [f'<path id="ae-{s.value}" d="{SIGN_GLYPHS[s]}"/>' for s in Sign]
    paths += [
        f'<path id="ae-{p.value}" d="{POINT_GLYPHS[p]}"/>'
        for p in ALL_POINTS
        if p in points and p in POINT_GLYPHS
    ]
    return "<defs>" + "".join(paths) + "</defs>"


def _zodiac(c: _Canvas) -> None:
    lay = c.layout
    ro, ri = lay.zodiac_outer, lay.zodiac_inner
    c.add('<g class="ae-zodiac">')
    c.add(f'<path class="ae-band" fill-rule="evenodd" d="{_ring_path(ro)}{_ring_path(ri)}"/>')
    ticks = []
    for deg in range(360):
        length = 9.0 if deg % 5 == 0 else 5.0
        (x1, y1), (x2, y2) = c.xy(deg, ri), c.xy(deg, ri + length)
        ticks.append(f"M{x1},{y1}L{x2},{y2}")
    c.add(f'<path class="ae-tick" d="{"".join(ticks)}"/>')
    for k, sign in enumerate(Sign):
        start = 30.0 * k
        element = element_of(sign)
        c.add(f'<g class="ae-sign ae-{element}" data-sign="{sign.value}">')
        c.add(f'<path class="ae-sector" d="{_sector(c, start, start + 30.0, ri, ro)}"/>')
        c.add(c.line(start, ri, start, ro, "ae-sign-edge"))
        c.add(c.glyph(sign.value, start + 15.0, lay.sign_glyph, lay.sign_scale, f"ae-{element}"))
        c.add("</g>")
    c.add("</g>")


def _ring_path(r: float) -> str:
    top, bottom = _f(CENTER - r), _f(CENTER + r)
    rr, cx = _f(r), _f(CENTER)
    return f"M{cx},{top}A{rr},{rr} 0 1 0 {cx},{bottom}A{rr},{rr} 0 1 0 {cx},{top}Z"


def _sector(c: _Canvas, start: float, end: float, ri: float, ro: float) -> str:
    (x1, y1), (x2, y2) = c.xy(start, ro), c.xy(end, ro)
    (x3, y3), (x4, y4) = c.xy(end, ri), c.xy(start, ri)
    o, i = _f(ro), _f(ri)
    return f"M{x1},{y1}A{o},{o} 0 0 0 {x2},{y2}L{x3},{y3}A{i},{i} 0 0 1 {x4},{y4}Z"


def _houses(c: _Canvas) -> None:
    lay, w = c.layout, c.wheel
    c.add('<g class="ae-houses">')
    edges = tuple(ring.edge for ring in lay.rings if ring.edge != lay.zodiac_inner)
    for r in (lay.house_outer, lay.aspect, *edges):
        c.add(f'<circle class="ae-circle" cx="{_f(CENTER)}" cy="{_f(CENTER)}" r="{_f(r)}"/>')
    for k, cusp in enumerate(w.cusps):
        house = k + 1
        nxt = w.cusps[(k + 1) % 12]
        middle = cusp + ((nxt - cusp) % 360.0) / 2.0
        c.add(f'<g class="ae-house" data-house="{house}">')
        c.add(c.line(cusp, lay.aspect, cusp, lay.zodiac_inner, "ae-cusp"))
        c.add(c.text(str(house), middle, lay.house_number, 15, "ae-house-number"))
        c.add("</g>")
    angles = {
        ChartPoint.ASCENDANT: w.ascendant,
        ChartPoint.DESCENDANT: w.ascendant + 180.0,
        ChartPoint.MC: w.mc,
        ChartPoint.IC: w.mc + 180.0,
    }
    for point, lon in angles.items():
        c.add(f'<g class="ae-angle" data-point="{point.value}" data-sign="{sign_of(lon).value}">')
        c.add(c.line(lon, lay.aspect, lon, lay.zodiac_outer + 8, "ae-axis"))
        c.add(c.text(AXIS_LABELS[point], lon, lay.zodiac_outer + 24, 16, "ae-axis-label"))
        c.add("</g>")
    c.add("</g>")


def _aspects(c: _Canvas) -> None:
    r = c.layout.aspect
    c.add('<g class="ae-aspects">')
    for line in c.wheel.lines:
        family = "minor" if line.aspect.aspect_class is AspectClass.MINOR else _FAMILY[line.aspect]
        minor = " ae-minor" if family == "minor" else ""
        (x1, y1), (x2, y2) = c.xy(line.first_longitude, r), c.xy(line.second_longitude, r)
        c.add(
            f'<line class="ae-aspect ae-{family}{minor}" data-aspect="{line.aspect.value}" '
            f'data-first="{line.first.value}" data-second="{line.second.value}" '
            f'x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}"/>'
        )
    c.add("</g>")


def _points(c: _Canvas, points: tuple[Placed, ...], ring: _Ring, which: str) -> None:
    shown = spread([p.longitude for p in points], ring.gap)
    c.add(f'<g class="ae-points ae-{which}">')
    for p, at in zip(points, shown, strict=True):
        lon = p.longitude % 360.0
        sign = sign_of(lon)
        house = f' data-house="{p.house}"' if p.house is not None else ""
        c.add(
            f'<g class="ae-point" data-point="{p.point.value}" data-sign="{sign.value}"{house} '
            f'data-longitude="{_f(lon)}" data-ring="{which}">'
        )
        c.add(c.line(lon, ring.edge, lon, ring.edge - 10, "ae-mark"))
        c.add(c.line(lon, ring.edge - 10, at, ring.glyph + 13 * ring.scale, "ae-pointer"))
        if p.point in POINT_GLYPHS:
            c.add(c.glyph(p.point.value, at, ring.glyph, ring.scale, "ae-body"))
        else:
            c.add(c.text(POINT_LABELS[p.point], at, ring.glyph, ring.font + 2, "ae-label"))
        in_sign = lon - 30.0 * list(Sign).index(sign)
        degrees = int(in_sign)
        minutes = min(59, int((in_sign - degrees) * 60.0))
        c.add(c.text(f"{degrees}°", at, ring.degree, ring.font, "ae-degree"))
        c.add(c.text(f"{minutes:02d}'", at, ring.minute, ring.font * 0.8, "ae-minute"))
        if p.retrograde:
            c.add(c.text("R", at, ring.retro, ring.font * 0.8, "ae-retrograde"))
        c.add("</g>")
    c.add("</g>")


_LEGEND_ROW = 36.0
_LEGEND_SCALE = 1.1


def _legend(c: _Canvas) -> None:
    """Glyph and pt-BR name of every point drawn, once, and of the twelve signs (ADR-0054)."""
    w = c.wheel
    drawn = {p.point for p in w.inner} | {p.point for p in w.outer or ()}
    points = [p for p in ALL_POINTS if p in drawn]
    left, right = VIEW + 30.0, VIEW + 225.0
    c.add('<g class="ae-legend">')
    c.add(f'<line class="ae-legend-rule" x1="{VIEW:g}" y1="40" x2="{VIEW:g}" y2="960"/>')
    c.add(f'<text class="ae-legend-heading" x="{_f(left)}" y="60" font-size="24">Legenda</text>')
    for x, heading in ((left, "Astros e pontos"), (right, "Signos")):
        c.add(f'<text class="ae-legend-column" x="{_f(x)}" y="108" font-size="16">{heading}</text>')
    for k, point in enumerate(points):
        y = _f(150.0 + k * _LEGEND_ROW)
        gx = _f(left + 12.0)
        c.add(f'<g class="ae-legend-item" data-point="{point.value}">')
        if point in POINT_GLYPHS:
            c.add(
                f'<use class="ae-glyph ae-body" href="#ae-{point.value}" '
                f'transform="translate({gx} {y}) scale({_f(_LEGEND_SCALE)})"/>'
            )
        else:
            c.add(
                f'<text class="ae-label" x="{gx}" y="{y}" font-size="15">'
                f"{POINT_LABELS[point]}</text>"
            )
        c.add(f'<text x="{_f(left + 34.0)}" y="{y}" font-size="17">{POINT_NAMES[point]}</text>')
        c.add("</g>")
    for k, sign in enumerate(Sign):
        y = _f(150.0 + k * _LEGEND_ROW)
        element = element_of(sign)
        c.add(f'<g class="ae-legend-item" data-sign="{sign.value}">')
        c.add(
            f'<use class="ae-glyph ae-{element}" href="#ae-{sign.value}" '
            f'transform="translate({_f(right + 12.0)} {y}) scale({_f(_LEGEND_SCALE)})"/>'
        )
        c.add(f'<text x="{_f(right + 34.0)}" y="{y}" font-size="17">{SIGN_NAMES[sign]}</text>')
        c.add("</g>")
    c.add("</g>")
