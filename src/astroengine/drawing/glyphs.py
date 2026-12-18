"""Original glyph artwork for the wheel (ADR-0049): stroked SVG paths in a 20 x 20 box centred
on the origin, drawn for this project and published with it under the AGPL."""

from __future__ import annotations

from enum import StrEnum

from astroengine.domain import ChartPoint, Sign


class Marker(StrEnum):
    """Chart points that are not bodies: drawn on the inner ring, never in aspect lines
    (ADR-0051)."""

    FORTUNE = "fortune"
    VERTEX = "vertex"


type Point = ChartPoint | Marker


def _circle(cx: float, cy: float, r: float) -> str:
    arc = f"A{r:g},{r:g} 0 1 1"
    return f"M{cx + r:g},{cy:g}{arc} {cx - r:g},{cy:g}{arc} {cx + r:g},{cy:g}Z"


POINT_GLYPHS: dict[Point, str] = {
    ChartPoint.SUN: _circle(0, 0, 8) + _circle(0, 0, 1.2),
    ChartPoint.MOON: "M2,-8.5A8.5,8.5 0 1 0 2,8.5A6.6,6.6 0 1 1 2,-8.5Z",
    ChartPoint.MERCURY: _circle(0, -0.5, 4.2)
    + "M0,3.7L0,10M-3,7.2L3,7.2M-4.2,-9.6A4.4,4.4 0 0 0 4.2,-9.6",
    ChartPoint.VENUS: _circle(0, -3.5, 5) + "M0,1.5L0,10M-3.6,6L3.6,6",
    ChartPoint.MARS: _circle(-2.5, 2.5, 5.2) + "M1.2,-1.2L8.5,-8.5M3.2,-8.5L8.5,-8.5L8.5,-3.2",
    ChartPoint.JUPITER: "M-7.5,-5.5C-5.5,-10 2,-9.5 -0.5,-3L-6.5,3.5L8.5,3.5M4.5,-9.5L4.5,9.5",
    ChartPoint.SATURN: "M-4.5,-10L-4.5,5M-7.5,-7L-1.5,-7M-4.5,-1.5C-2,-5.5 5,-5.5 4.5,0"
    "C4,3.5 1.5,5 2.5,7.5C3,9 5.5,9.5 7,8",
    ChartPoint.URANUS: "M-6.5,-9.5L-6.5,1M6.5,-9.5L6.5,1M-6.5,-4.2L6.5,-4.2M0,-9.5L0,3.5"
    + _circle(0, 6.5, 2.8),
    ChartPoint.NEPTUNE: "M-7.5,-8.5C-7.5,-1 7.5,-1 7.5,-8.5M0,-10L0,10M-4,6L4,6"
    "M-9,-6.5L-7.5,-8.5L-6,-6.5M6,-6.5L7.5,-8.5L9,-6.5M-1.5,-8L0,-10L1.5,-8",
    ChartPoint.PLUTO: "M-6.5,-7.5A6.5,6.5 0 0 0 6.5,-7.5"
    + _circle(0, -7, 2.6)
    + "M0,-1L0,10M-4,5.5L4,5.5",
    ChartPoint.NORTH_NODE: "M-5,4C-9.5,-2 -6,-9.5 0,-9.5C6,-9.5 9.5,-2 5,4"
    + _circle(-5, 6.6, 2.6)
    + _circle(5, 6.6, 2.6),
    ChartPoint.SOUTH_NODE: "M-5,-4C-9.5,2 -6,9.5 0,9.5C6,9.5 9.5,2 5,-4"
    + _circle(-5, -6.6, 2.6)
    + _circle(5, -6.6, 2.6),
    ChartPoint.CHIRON: "M-1.5,-10L-1.5,3.5M-1.5,-5.5L4.5,-10M-1.5,-5.5L4.5,-1.5"
    + _circle(-1.5, 6.8, 3.2),
    ChartPoint.LILITH: "M1.5,-10A5.2,5.2 0 1 0 1.5,0.4A4,4 0 1 1 1.5,-10Z"
    "M-1,0.6L-1,10M-4.5,6.5L2.5,6.5",
    # ADR-0060: sickle, lozenge, star and hearth, each over a short cross (Vesta on an altar).
    ChartPoint.CERES: "M-5,-8.5C-1,-11 5,-8.5 4.5,-4C4,-0.5 1,0.5 0,0.5M0,0.5L0,10M-4,6L4,6",
    ChartPoint.PALLAS: "M0,-10L5,-4.5L0,1L-5,-4.5ZM0,1L0,10M-4,6L4,6",
    ChartPoint.JUNO: "M0,-10L0,10M-4.5,-7.5L4.5,-2.5M4.5,-7.5L-4.5,-2.5M-4,6L4,6",
    ChartPoint.VESTA: "M-6,-9L0,-1L6,-9M-8,2L8,2M-5,2L-5,9L5,9L5,2",
    Marker.FORTUNE: _circle(0, 0, 8) + "M-5.6,-5.6L5.6,5.6M5.6,-5.6L-5.6,5.6",
    Marker.VERTEX: "M-9,-6L-4.5,7L0,-6M2.5,-1.5L9,7M9,-1.5L2.5,7",
}

SIGN_GLYPHS: dict[Sign, str] = {
    Sign.ARIES: "M0,9L0,-2.5M0,-2.5C-0.5,-9.5 -9,-10.5 -9,-4.5M0,-2.5C0.5,-9.5 9,-10.5 9,-4.5",
    Sign.TAURUS: _circle(0, 3, 6) + "M-9,-8.5C-6,-8.5 -5.5,-3 0,-3C5.5,-3 6,-8.5 9,-8.5",
    Sign.GEMINI: "M-7.5,-8.5C-3,-6.5 3,-6.5 7.5,-8.5M-7.5,8.5C-3,6.5 3,6.5 7.5,8.5"
    "M-3,-6.8L-3,6.8M3,-6.8L3,6.8",
    Sign.CANCER: _circle(-5, -3, 2.6)
    + _circle(5, 3, 2.6)
    + "M-5,-5.6C0,-9.5 6,-7.5 8.5,-4M5,5.6C0,9.5 -6,7.5 -8.5,4",
    Sign.LEO: _circle(-5, 3.5, 3)
    + "M-2,3.5C-3.5,-4.5 0,-9 3.5,-9C7.5,-9 9,-4.5 6,-0.5C4,2.5 4,6 6,8C7,9 9,8.5 9,7",
    Sign.VIRGO: "M-9,-6L-9,6M-9,-3.5C-9,-8 -4.5,-8 -4.5,-3.5L-4.5,6M-4.5,-3.5C-4.5,-8 0,-8 0,-3.5"
    "L0,6M0,-3.5C0,-8 4.5,-8 4.5,-3.5L4.5,4C4.5,7.5 2,9.5 0.5,9.5M4.5,2.5C7.5,2.5 9,5 8.5,9",
    Sign.LIBRA: "M-9,7L9,7M-9,2.5L-4,2.5C-6.5,-2.5 -3.5,-8 0,-8C3.5,-8 6.5,-2.5 4,2.5L9,2.5",
    Sign.SCORPIO: "M-9,-6L-9,6M-9,-3.5C-9,-8 -4.5,-8 -4.5,-3.5L-4.5,6M-4.5,-3.5C-4.5,-8 0,-8 0,-3.5"
    "L0,6M0,-3.5C0,-8 4.5,-8 4.5,-3.5L4.5,5.5L8.5,9M5.5,9L8.5,9L8.5,6",
    Sign.SAGITTARIUS: "M-8.5,8.5L8.5,-8.5M2,-8.5L8.5,-8.5L8.5,-2M-5.5,-1L1,5.5",
    Sign.CAPRICORN: "M-9,-7.5C-7,-7.5 -6,-5.5 -6,-3L-6,6M-6,-3C-6,-8.5 1,-8.5 1,-3L1,5"
    "C1,9.5 9,9.5 9,5C9,1 3.5,1 1,4.5",
    Sign.AQUARIUS: "M-9,-1.5L-5,-5L-1,-1.5L3,-5L7,-1.5L9,-3.3M-9,4.5L-5,1L-1,4.5L3,1L7,4.5L9,2.7",
    Sign.PISCES: "M-8,-9C-3,-5 -3,5 -8,9M8,-9C3,-5 3,5 8,9M-5,0L5,0",
}

# Text labels for points without a glyph (the outer chart's angles in a bi-wheel).
POINT_LABELS: dict[Point, str] = {
    ChartPoint.ASCENDANT: "AC",
    ChartPoint.MC: "MC",
}
AXIS_LABELS: dict[ChartPoint, str] = {
    ChartPoint.ASCENDANT: "AC",
    ChartPoint.DESCENDANT: "DC",
    ChartPoint.MC: "MC",
    ChartPoint.IC: "FC",
}

# Fixed pt-BR names for the legend (ADR-0054).
POINT_NAMES: dict[Point, str] = {
    ChartPoint.SUN: "Sol",
    ChartPoint.MOON: "Lua",
    ChartPoint.MERCURY: "Mercúrio",
    ChartPoint.VENUS: "Vênus",
    ChartPoint.MARS: "Marte",
    ChartPoint.JUPITER: "Júpiter",
    ChartPoint.SATURN: "Saturno",
    ChartPoint.URANUS: "Urano",
    ChartPoint.NEPTUNE: "Netuno",
    ChartPoint.PLUTO: "Plutão",
    ChartPoint.NORTH_NODE: "Nodo Norte",
    ChartPoint.SOUTH_NODE: "Nodo Sul",
    ChartPoint.CHIRON: "Quíron",
    ChartPoint.LILITH: "Lilith",
    ChartPoint.CERES: "Ceres",
    ChartPoint.PALLAS: "Palas",
    ChartPoint.JUNO: "Juno",
    ChartPoint.VESTA: "Vesta",
    ChartPoint.ASCENDANT: "Ascendente",
    ChartPoint.MC: "Meio do Céu",
    ChartPoint.DESCENDANT: "Descendente",
    ChartPoint.IC: "Fundo do Céu",
    Marker.FORTUNE: "Parte da Fortuna",
    Marker.VERTEX: "Vértice",
}
SIGN_NAMES: dict[Sign, str] = {
    Sign.ARIES: "Áries",
    Sign.TAURUS: "Touro",
    Sign.GEMINI: "Gêmeos",
    Sign.CANCER: "Câncer",
    Sign.LEO: "Leão",
    Sign.VIRGO: "Virgem",
    Sign.LIBRA: "Libra",
    Sign.SCORPIO: "Escorpião",
    Sign.SAGITTARIUS: "Sagitário",
    Sign.CAPRICORN: "Capricórnio",
    Sign.AQUARIUS: "Aquário",
    Sign.PISCES: "Peixes",
}
