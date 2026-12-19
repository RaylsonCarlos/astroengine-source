"""Brazilian Portuguese names and title patterns for interpretation sections (ADR-0044)."""

from __future__ import annotations

from astroengine.domain import (
    AspectType,
    ChartPoint,
    DeclinationType,
    Dignity,
    FixedStar,
    LotName,
    LunarPhaseName,
    PatternType,
    SectName,
    Sign,
)
from astroengine.domain.lunations import LunationPhase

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
PATTERN_NAMES: dict[PatternType, str] = {
    PatternType.GRAND_TRINE: "Grande trígono",
    PatternType.T_SQUARE: "T-quadrada",
    PatternType.GRAND_CROSS: "Grande cruz",
    PatternType.YOD: "Yod",
    PatternType.KITE: "Pipa",
    PatternType.MYSTIC_RECTANGLE: "Retângulo místico",
    PatternType.GRAND_SEXTILE: "Grande sextil",
    PatternType.STELLIUM: "Stellium",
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


def aspect_pattern(
    kind: PatternType,
    points: tuple[ChartPoint, ...],
    apex: ChartPoint | None = None,
    sign: Sign | None = None,
    house: int | None = None,
) -> str:
    """'T-quadrada com ápice em Marte: Sol, Lua e Marte'; 'Stellium em Leão: ...' (ADR-0068)."""
    names = [POINT_NAMES[p] for p in points]
    listed = f"{', '.join(names[:-1])} e {names[-1]}"
    if sign is not None:
        where = f" em {SIGN_NAMES[sign]}"
    elif house is not None:
        where = f" na casa {house}"
    elif apex is not None:
        where = f" com ápice em {POINT_NAMES[apex]}"
    else:
        where = ""
    return f"{PATTERN_NAMES[kind]}{where}: {listed}"


def natal_void_of_course(sign: Sign) -> str:
    return f"Nascimento com a Lua fora de curso em {SIGN_NAMES[sign]}"


def void_of_course(sign: Sign, next_sign: Sign) -> str:
    """'Lua fora de curso em Áries, até entrar em Touro' (ADR-0069)."""
    return f"Lua fora de curso em {SIGN_NAMES[sign]}, até entrar em {SIGN_NAMES[next_sign]}"


def house_ruler(ruler: ChartPoint, house: int, ruler_house: int) -> str:
    return f"{POINT_NAMES[ruler]}, regente da casa {house}, na casa {ruler_house}"


def dignity(point: ChartPoint, kind: Dignity) -> str:
    return f"{POINT_NAMES[point]} em {DIGNITY_NAMES[kind]}"


def sect(chart: SectName) -> str:
    return "Mapa diurno" if chart is SectName.DAY else "Mapa noturno"


def lunar_phase(name: LunarPhaseName) -> str:
    return f"Nascimento na fase de {LUNAR_PHASE_NAMES[name]}"


LOT_NAMES: dict[LotName, str] = {
    LotName.FORTUNE: FORTUNE,
    LotName.SPIRIT: "Parte do Espírito",
    LotName.EROS: "Parte de Eros",
    LotName.NECESSITY: "Parte da Necessidade",
    LotName.COURAGE: "Parte da Coragem",
    LotName.VICTORY: "Parte da Vitória",
    LotName.NEMESIS: "Parte de Nêmesis",
}


_RECEPTION_NAMES = {
    "domicile": "por domicílio",
    "exaltation": "por exaltação",
    "mixed": "por domicílio e exaltação",
}


def mutual_reception(first: ChartPoint, second: ChartPoint, kind: str) -> str:
    """'Sol e Vênus em recepção mútua por exaltação' (ADR-0074)."""
    return (
        f"{POINT_NAMES[first]} e {POINT_NAMES[second]} em recepção mútua {_RECEPTION_NAMES[kind]}"
    )


def antiscion(first: ChartPoint, second: ChartPoint, kind: str) -> str:
    """'Marte no contra-antiscion de Netuno' (ADR-0074)."""
    name = "antiscion" if kind == "antiscion" else "contra-antiscion"
    return f"{POINT_NAMES[first]} no {name} {_with_article(second, 'de')}"


NO_HYLEG = "Nenhum ponto como hyleg"  # Bonatti (ADR-0088)


def hyleg(point: str) -> str:
    """'Sol como hyleg'; 'Parte da Fortuna como hyleg' (ADR-0075, ADR-0088)."""
    if point == "syzygy":
        return "Grau da lua nova pré-natal como hyleg"
    name = FORTUNE if point == "fortune" else POINT_NAMES[ChartPoint(point)]
    return f"{name} como hyleg"


def alcocoden(point: ChartPoint) -> str:
    return f"{POINT_NAMES[point]} como alcocoden"


def paulus_lot(lot: LotName, sign: Sign, house: int) -> str:
    """A lot of Paulus other than Fortune (ADR-0073): its sign goes in the title."""
    return f"{LOT_NAMES[lot]} em {SIGN_NAMES[sign]} na casa {house}"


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


def _by(point: ChartPoint) -> str:
    """'pelo Sol', 'pela Lua', 'por Marte'."""
    article = _ARTICLES.get(point)
    by = {"o": "pelo", "a": "pela"}.get(article or "", "por")
    return f"{by} {POINT_NAMES[point]}"


def planetary_day(ruler: ChartPoint) -> str:
    """'Dia de Marte' (ADR-0077)."""
    return f"Dia {_with_article(ruler, 'de')}"


def planetary_hour(number: int, ruler: ChartPoint) -> str:
    """'Hora 5: hora de Vênus' (ADR-0077)."""
    return f"Hora {number}: hora {_with_article(ruler, 'de')}"


def profection_month(number: int, house: int, sign: Sign, lord: ChartPoint) -> str:
    """'Mês 3 da profecção: casa 9, em Câncer, regido pela Lua' (ADR-0076)."""
    return f"Mês {number} da profecção: casa {house}, em {SIGN_NAMES[sign]}, regido {_by(lord)}"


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


def peregrine(point: ChartPoint) -> str:
    ending = "peregrina" if _ARTICLES.get(point) == "a" else "peregrino"
    return f"{POINT_NAMES[point]} {ending}"


def prenatal_syzygy(phase: LunationPhase, sign: Sign) -> str:
    """'Lua nova pré-natal em Áries' (ADR-0078)."""
    name = "Lua nova" if phase is LunationPhase.NEW else "Lua cheia"
    return f"{name} pré-natal em {SIGN_NAMES[sign]}"


def almuten(point: ChartPoint) -> str:
    return f"{POINT_NAMES[point]} como almuten do mapa"


def progressed_lunar_phase(name: LunarPhaseName) -> str:
    return f"Lunação progredida na fase de {LUNAR_PHASE_NAMES[name]}"


def return_angle_in_sign(angle: ChartPoint, sign: Sign) -> str:
    return f"{POINT_NAMES[angle]} da revolução solar em {SIGN_NAMES[sign]}"


def return_in_house(point: ChartPoint, house: int) -> str:
    return f"{POINT_NAMES[point]} na casa {house} da revolução solar"


def planet_return_in_house(point: ChartPoint, house: int) -> str:
    """'Marte na casa 5 da revolução de Marte' (ADR-0070)."""
    return f"{POINT_NAMES[point]} na casa {house} da revolução {_with_article(point, 'de')}"


def half_return_in_house(house: int) -> str:
    return f"Sol na casa {house} da meia revolução solar"


HORARY_CONSIDERATIONS: dict[str, str] = {  # ADR-0081
    "asc_early": "Ascendente nos primeiros graus",
    "asc_late": "Ascendente nos últimos graus",
    "moon_void": "Lua fora de curso",
    "moon_via_combusta": "Lua na via combusta",
    "saturn_in_first": "Saturno na casa 1",
    "saturn_in_seventh": "Saturno na casa 7",
    "asc_ruler_combust": "Regente do Ascendente combusto",
    "hour_disagrees": "Hora planetária sem concordância",
}
HORARY_OUTCOMES: dict[str, str] = {  # ADR-0082
    "perfection": "Perfeição",
    "translation": "Translação de luz",
    "collection": "Coleção de luz",
    "prohibition": "Proibição",
    "refranation": "Refranação",
    "none": "Sem perfeição",
}


def horary_consideration(code: str) -> str:
    """'Lua fora de curso' (ADR-0081)."""
    return HORARY_CONSIDERATIONS[code]


def horary_quesited(house: int, ruler: ChartPoint) -> str:
    """'Casa 7 do assunto, regida por Vênus' (ADR-0081)."""
    return f"Casa {house} do assunto, regida {_by(ruler)}"


def horary_perfection(outcome: str, first: ChartPoint, second: ChartPoint) -> str:
    """'Perfeição entre Marte e Vênus' (ADR-0082)."""
    return f"{HORARY_OUTCOMES[outcome]} entre {POINT_NAMES[first]} e {POINT_NAMES[second]}"


def ingress(body: ChartPoint, sign: Sign, ascendant: Sign) -> str:
    """'Ingresso do Sol em Áries: Ascendente em Leão' (ADR-0085)."""
    where = f"{_with_article(body, 'de')} em {SIGN_NAMES[sign]}"
    return f"Ingresso {where}: Ascendente em {SIGN_NAMES[ascendant]}"


LINE_NAMES = {"asc": "Ascendente", "dsc": "Descendente", "mc": "Meio do Céu", "ic": "Fundo do Céu"}


def astrocartography_line(point: ChartPoint, line: str, km: float) -> str:
    """'Linha de Vênus no Meio do Céu, a 120 km' (ADR-0086)."""
    return f"Linha {_with_article(point, 'de')} no {LINE_NAMES[line]}, a {km:.0f} km"
