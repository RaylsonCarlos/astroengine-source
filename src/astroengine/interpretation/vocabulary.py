"""Brazilian Portuguese names and title patterns for interpretation sections (ADR-0044)."""

from __future__ import annotations

from astroengine.domain import AspectType, ChartPoint, Sign

POINT_NAMES: dict[ChartPoint, str] = {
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
    ChartPoint.ASCENDANT: "Ascendente",
    ChartPoint.MC: "Meio do Céu",
}
# Article used before the name after a preposition ("com a Lua", "com Marte").
_ARTICLES: dict[ChartPoint, str] = {
    ChartPoint.SUN: "o",
    ChartPoint.MOON: "a",
    ChartPoint.NORTH_NODE: "o",
    ChartPoint.ASCENDANT: "o",
    ChartPoint.MC: "o",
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
ASPECT_NAMES: dict[AspectType, str] = {
    AspectType.CONJUNCTION: "conjunção",
    AspectType.SEXTILE: "sextil",
    AspectType.SQUARE: "quadratura",
    AspectType.TRINE: "trígono",
    AspectType.OPPOSITION: "oposição",
}
ELEMENT_NAMES = {"fire": "Fogo", "earth": "Terra", "air": "Ar", "water": "Água"}
MODALITY_NAMES = {"cardinal": "Cardinal", "fixed": "Fixa", "mutable": "Mutável"}


def _with_article(point: ChartPoint, preposition: str) -> str:
    name = POINT_NAMES[point]
    article = _ARTICLES.get(point)
    if article is None:
        return f"{preposition} {name}"
    if preposition == "a":  # crase: a + a = à, a + o = ao
        return f"{'à' if article == 'a' else 'ao'} {name}"
    return f"{preposition} {article} {name}"


def in_sign(point: ChartPoint, sign: Sign) -> str:
    return f"{POINT_NAMES[point]} em {SIGN_NAMES[sign]}"


def in_house(point: ChartPoint, house: int) -> str:
    return f"{POINT_NAMES[point]} na casa {house}"


def aspect(first: ChartPoint, kind: AspectType, second: ChartPoint) -> str:
    preposition = "a" if kind is AspectType.OPPOSITION else "com"
    return f"{POINT_NAMES[first]} em {ASPECT_NAMES[kind]} {_with_article(second, preposition)}"


def element_emphasis(element: str) -> str:
    return f"Ênfase no elemento {ELEMENT_NAMES[element]}"


def element_absence(element: str) -> str:
    return f"Ausência do elemento {ELEMENT_NAMES[element]}"


def modality_emphasis(modality: str) -> str:
    return f"Ênfase na modalidade {MODALITY_NAMES[modality]}"
