"""Brazilian Portuguese names and title patterns for interpretation sections (ADR-0044)."""

from __future__ import annotations

from astroengine.domain import (
    AspectType,
    ChartPoint,
    DeclinationType,
    Dignity,
    FixedStar,
    LunarPhaseName,
    SectName,
    Sign,
)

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
}
# Article used before the name after a preposition ("com a Lua", "com Marte").
_ARTICLES: dict[ChartPoint, str] = {
    ChartPoint.SUN: "o",
    ChartPoint.MOON: "a",
    ChartPoint.NORTH_NODE: "o",
    ChartPoint.SOUTH_NODE: "o",
    ChartPoint.ASCENDANT: "o",
    ChartPoint.MC: "o",
    ChartPoint.DESCENDANT: "o",
    ChartPoint.IC: "o",
}
# Fixed stars by their usual names (ADR-0060).
STAR_NAMES: dict[FixedStar, str] = {
    FixedStar.ALGOL: "Algol",
    FixedStar.ALCYONE: "Alcyone",
    FixedStar.ALDEBARAN: "Aldebaran",
    FixedStar.RIGEL: "Rigel",
    FixedStar.CAPELLA: "Capella",
    FixedStar.BETELGEUSE: "Betelgeuse",
    FixedStar.SIRIUS: "Sirius",
    FixedStar.CANOPUS: "Canopus",
    FixedStar.CASTOR: "Castor",
    FixedStar.POLLUX: "Pollux",
    FixedStar.PROCYON: "Procyon",
    FixedStar.REGULUS: "Regulus",
    FixedStar.SPICA: "Spica",
    FixedStar.ARCTURUS: "Arcturus",
    FixedStar.ZUBENELGENUBI: "Zubenelgenubi",
    FixedStar.ZUBENESCHAMALI: "Zubeneschamali",
    FixedStar.ANTARES: "Antares",
    FixedStar.VEGA: "Vega",
    FixedStar.ALTAIR: "Altair",
    FixedStar.DENEB_ALGEDI: "Deneb Algedi",
    FixedStar.FOMALHAUT: "Fomalhaut",
    FixedStar.ACHERNAR: "Achernar",
}
DECLINATION_NAMES: dict[DeclinationType, str] = {
    DeclinationType.PARALLEL: "paralelo",
    DeclinationType.CONTRAPARALLEL: "contraparalelo",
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
    AspectType.QUINCUNX: "quincúncio",
    AspectType.SEMISEXTILE: "semissextil",
    AspectType.SEMISQUARE: "semiquadratura",
    AspectType.SESQUIQUADRATE: "sesquiquadratura",
    AspectType.QUINTILE: "quintil",
    AspectType.BIQUINTILE: "biquintil",
}
DIGNITY_NAMES: dict[Dignity, str] = {
    Dignity.DOMICILE: "domicílio",
    Dignity.EXALTATION: "exaltação",
    Dignity.DETRIMENT: "exílio",
    Dignity.FALL: "queda",
}
LUNAR_PHASE_NAMES: dict[LunarPhaseName, str] = {
    LunarPhaseName.NEW: "Lua Nova",
    LunarPhaseName.CRESCENT: "Lua Crescente",
    LunarPhaseName.FIRST_QUARTER: "Quarto Crescente",
    LunarPhaseName.GIBBOUS: "Lua Gibosa",
    LunarPhaseName.FULL: "Lua Cheia",
    LunarPhaseName.DISSEMINATING: "Lua Disseminadora",
    LunarPhaseName.LAST_QUARTER: "Quarto Minguante",
    LunarPhaseName.BALSAMIC: "Lua Balsâmica",
}
LUNATION_NAMES = {"new": "Lua nova", "full": "Lua cheia"}
FORTUNE = "Parte da Fortuna"
VERTEX = "Vértice"
ELEMENT_NAMES = {"fire": "Fogo", "earth": "Terra", "air": "Ar", "water": "Água"}
MODALITY_NAMES = {"cardinal": "Cardinal", "fixed": "Fixa", "mutable": "Mutável"}


def _with_article(point: ChartPoint, preposition: str) -> str:
    name = POINT_NAMES[point]
    article = _ARTICLES.get(point)
    if article is None:
        return f"{preposition} {name}"
    if preposition == "a":  # crase: a + a = à, a + o = ao
        return f"{'à' if article == 'a' else 'ao'} {name}"
    if preposition == "de":  # de + a = da, de + o = do
        return f"d{article} {name}"
    return f"{preposition} {article} {name}"


def in_sign(point: ChartPoint, sign: Sign) -> str:
    return f"{POINT_NAMES[point]} em {SIGN_NAMES[sign]}"


def in_house(point: ChartPoint, house: int) -> str:
    return f"{POINT_NAMES[point]} na casa {house}"


def aspect(first: ChartPoint, kind: AspectType, second: ChartPoint) -> str:
    preposition = "a" if kind is AspectType.OPPOSITION else "com"
    return f"{POINT_NAMES[first]} em {ASPECT_NAMES[kind]} {_with_article(second, preposition)}"


def house_ruler(ruler: ChartPoint, house: int, ruler_house: int) -> str:
    return f"{POINT_NAMES[ruler]}, regente da casa {house}, na casa {ruler_house}"


def dignity(point: ChartPoint, kind: Dignity) -> str:
    return f"{POINT_NAMES[point]} em {DIGNITY_NAMES[kind]}"


def sect(chart: SectName) -> str:
    return "Mapa diurno" if chart is SectName.DAY else "Mapa noturno"


def lunar_phase(name: LunarPhaseName) -> str:
    return f"Nascimento na fase de {LUNAR_PHASE_NAMES[name]}"


def lot_in_sign(lot: str, sign: Sign) -> str:
    """``lot``: ``FORTUNE`` or ``VERTEX`` (named, not a ChartPoint)."""
    return f"{lot} em {SIGN_NAMES[sign]}"


def lot_in_house(lot: str, house: int) -> str:
    return f"{lot} na casa {house}"


def lunation(phase: str, sign: Sign, house: int) -> str:
    """``phase``: ``new`` or ``full`` (ADR-0053)."""
    return f"{LUNATION_NAMES[phase]} em {SIGN_NAMES[sign]} na casa {house}"


def out_of_bounds(point: ChartPoint) -> str:
    return f"{POINT_NAMES[point]} fora dos limites"


def declination_aspect(first: ChartPoint, kind: DeclinationType, second: ChartPoint) -> str:
    """'Sol paralelo à Lua' (ADR-0059)."""
    return f"{POINT_NAMES[first]} {DECLINATION_NAMES[kind]} {_with_article(second, 'a')}"


def fixed_star(point: ChartPoint, star: FixedStar) -> str:
    return f"{POINT_NAMES[point]} em conjunção com {STAR_NAMES[star]}"


def profection_house(house: int, sign: Sign) -> str:
    return f"Ano de profecção da casa {house}, em {SIGN_NAMES[sign]}"


def lord_of_year(point: ChartPoint) -> str:
    return f"{POINT_NAMES[point]} como regente do ano"


def firdaria_period(lord: ChartPoint) -> str:
    """'Período do Sol na firdária' (ADR-0065)."""
    return f"Período {_with_article(lord, 'de')} na firdária"


_RELEASING_LOTS = {"spirit": "do Espírito", "fortune": "da Fortuna"}


def releasing_period(lot: str, level: int, sign: Sign) -> str:
    """'Liberação zodiacal do Espírito, nível 1: Capricórnio' (ADR-0065)."""
    return f"Liberação zodiacal {_RELEASING_LOTS[lot]}, nível {level}: {SIGN_NAMES[sign]}"


def direction(promissor: ChartPoint, kind: AspectType, angle: ChartPoint, converse: bool) -> str:
    """'Saturno dirigido em quadratura com o Ascendente (conversa)' (ADR-0066)."""
    title = f"{POINT_NAMES[promissor]} dirigido {_aspect_phrase(kind, angle)}"
    return f"{title} (conversa)" if converse else title


def element_emphasis(element: str) -> str:
    return f"Ênfase no elemento {ELEMENT_NAMES[element]}"


def element_absence(element: str) -> str:
    return f"Ausência do elemento {ELEMENT_NAMES[element]}"


def modality_emphasis(modality: str) -> str:
    return f"Ênfase na modalidade {MODALITY_NAMES[modality]}"


# --- other techniques (ADR-0048) -----------------------------------------------------------

_PEOPLE = {"first": "da primeira pessoa", "second": "da segunda pessoa"}
_OTHER = {"first": "second", "second": "first"}


def _aspect_phrase(kind: AspectType, second: ChartPoint) -> str:
    preposition = "a" if kind is AspectType.OPPOSITION else "com"
    return f"em {ASPECT_NAMES[kind]} {_with_article(second, preposition)}"


def transit_aspect(transiting: ChartPoint, kind: AspectType, natal: ChartPoint) -> str:
    return f"{POINT_NAMES[transiting]} em trânsito {_aspect_phrase(kind, natal)} natal"


def transit_in_house(transiting: ChartPoint, house: int) -> str:
    return f"{POINT_NAMES[transiting]} em trânsito pela casa {house}"


def synastry_aspect(first: ChartPoint, kind: AspectType, second: ChartPoint) -> str:
    """``first`` belongs to the first person, ``second`` to the second."""
    return (
        f"{POINT_NAMES[first]} {_PEOPLE['first']} {_aspect_phrase(kind, second)} "
        f"{_PEOPLE['second']}"
    )


def synastry_declination(first: ChartPoint, kind: DeclinationType, second: ChartPoint) -> str:
    """``first`` belongs to the first person, ``second`` to the second (ADR-0059)."""
    return (
        f"{POINT_NAMES[first]} {_PEOPLE['first']} {DECLINATION_NAMES[kind]} "
        f"{_with_article(second, 'a')} {_PEOPLE['second']}"
    )


def synastry_overlay(point: ChartPoint, owner: str, house: int) -> str:
    return f"{POINT_NAMES[point]} {_PEOPLE[owner]} na casa {house} {_PEOPLE[_OTHER[owner]]}"


def composite_in_sign(point: ChartPoint, sign: Sign) -> str:
    return f"{POINT_NAMES[point]} do composto em {SIGN_NAMES[sign]}"


def composite_in_house(point: ChartPoint, house: int) -> str:
    return f"{POINT_NAMES[point]} do composto na casa {house}"


def composite_aspect(first: ChartPoint, kind: AspectType, second: ChartPoint) -> str:
    return f"{POINT_NAMES[first]} do composto {_aspect_phrase(kind, second)}"


def transit_declination(transiting: ChartPoint, kind: DeclinationType, natal: ChartPoint) -> str:
    """'Saturno em trânsito paralelo ao Sol natal' (ADR-0063)."""
    return (
        f"{POINT_NAMES[transiting]} em trânsito {DECLINATION_NAMES[kind]} "
        f"{_with_article(natal, 'a')} natal"
    )


def composite_declination(first: ChartPoint, kind: DeclinationType, second: ChartPoint) -> str:
    """'Vênus do composto paralelo a Marte' (ADR-0063)."""
    return (
        f"{POINT_NAMES[first]} do composto {DECLINATION_NAMES[kind]} {_with_article(second, 'a')}"
    )


def _progressed(point: ChartPoint) -> str:
    ending = "progredida" if _ARTICLES.get(point) == "a" else "progredido"
    return f"{POINT_NAMES[point]} {ending}"


def progressed_in_sign(point: ChartPoint, sign: Sign) -> str:
    return f"{_progressed(point)} em {SIGN_NAMES[sign]}"


def progressed_in_house(point: ChartPoint, house: int) -> str:
    return f"{_progressed(point)} na casa {house}"


def return_angle_in_sign(angle: ChartPoint, sign: Sign) -> str:
    return f"{POINT_NAMES[angle]} da revolução solar em {SIGN_NAMES[sign]}"


def return_in_house(point: ChartPoint, house: int) -> str:
    return f"{POINT_NAMES[point]} na casa {house} da revolução solar"
