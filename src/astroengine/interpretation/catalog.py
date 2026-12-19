"""The interpretation catalog: original texts in TOML files, one directory per language
(ADR-0044). Every key must be present; texts are selected, never composed."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from itertools import combinations, combinations_with_replacement
from pathlib import Path

from astroengine.domain import (
    ASTEROIDS,
    EXTRA_LOTS,
    ChartPoint,
    Dignity,
    FixedStar,
    LunarPhaseName,
    PatternType,
    SectName,
    Sign,
)
from astroengine.domain.horary import Consideration, Outcome

TEXTS_DIR = Path(__file__).parent / "texts"


class Language(StrEnum):
    PT_BR = "pt-BR"


class Family(StrEnum):
    """Aspects share a text per family (ADR-0044)."""

    CONJUNCTION = "conjunction"
    FLOWING = "flowing"  # sextile, trine
    TENSE = "tense"  # square, opposition
    MINOR = "minor"  # quincunx, semisextile, semisquare, sesquiquadrate, (bi)quintile (ADR-0047)


PLANETS: tuple[ChartPoint, ...] = (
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
)
ANGLES: tuple[ChartPoint, ...] = (ChartPoint.ASCENDANT, ChartPoint.MC)
SENSITIVE: tuple[ChartPoint, ...] = (ChartPoint.CHIRON, ChartPoint.LILITH)  # ADR-0047
SLOW: tuple[ChartPoint, ...] = PLANETS[5:]  # Jupiter to Pluto: transits with text (ADR-0048)
ELEMENTS = ("fire", "earth", "air", "water")
MODALITIES = ("cardinal", "fixed", "mutable")
HOUSES = tuple(str(h) for h in range(1, 13))
SIGNS = tuple(s.value for s in Sign)
FAMILIES = tuple(f.value for f in Family if f is not Family.MINOR)  # the three major families
H_HOUSES = tuple(f"h{h}" for h in HOUSES)  # ADR-0047 keys: [chiron.h1], [h1.h7]
DIGNITIES = tuple(d.value for d in Dignity)
OUTER_DIGNITIES = (Dignity.DOMICILE.value, Dignity.DETRIMENT.value)  # modern rulership only

# File name -> table -> keys. The catalog of every language has exactly these entries.
SCHEMA: dict[str, dict[str, tuple[str, ...]]] = {
    "natal/body_in_sign": {p.value: SIGNS for p in PLANETS},
    "natal/angle_in_sign": {a.value: SIGNS for a in ANGLES},
    "natal/body_in_house": {p.value: HOUSES for p in PLANETS},
    "natal/node": {"sign": SIGNS, "house": HOUSES},
    "natal/aspects": {f"{a.value}-{b.value}": FAMILIES for a, b in combinations(PLANETS, 2)},
    "natal/angle_aspects": {f"{p.value}-{a.value}": FAMILIES for p in PLANETS for a in ANGLES},
    "natal/balance": {
        "element_emphasis": ELEMENTS,
        "element_absence": ELEMENTS,
        "modality_emphasis": MODALITIES,
    },
    "natal/chiron_lilith": {p.value: SIGNS + H_HOUSES for p in SENSITIVE},
    "natal/chiron_lilith_aspects": {
        f"{p.value}-{s.value}": FAMILIES for p in PLANETS + ANGLES for s in SENSITIVE
    },
    "natal/rulers": {h: H_HOUSES for h in H_HOUSES},
    "natal/minor_aspects": {
        f"{a.value}-{b.value}": ("minor",)
        for a, b in [*combinations(PLANETS, 2), *((p, a) for p in PLANETS for a in ANGLES)]
    },
    # ADR-0048: other techniques
    "transits/aspects": {f"{t.value}-{n.value}": FAMILIES for t in SLOW for n in PLANETS + ANGLES},
    "transits/in_house": {t.value: H_HOUSES for t in SLOW},
    "synastry/aspects": {
        f"{a.value}-{b.value}": FAMILIES for a, b in combinations_with_replacement(PLANETS, 2)
    },
    "synastry/angle_aspects": {f"{p.value}-{a.value}": FAMILIES for p in PLANETS for a in ANGLES},
    "synastry/overlays": {p.value: H_HOUSES for p in PLANETS},
    "composite/body_in_sign": {p.value: SIGNS for p in PLANETS},
    "composite/angle_in_sign": {a.value: SIGNS for a in ANGLES},
    "composite/body_in_house": {p.value: H_HOUSES for p in PLANETS},
    "composite/aspects": {f"{a.value}-{b.value}": FAMILIES for a, b in combinations(PLANETS, 2)},
    "progressions/progressed": {"moon": SIGNS + H_HOUSES, "sun": SIGNS},
    "natal/hyleg": {  # ADR-0075
        "hyleg": ("sun", "moon", "ruler", "ascendant", "fortune", "syzygy", "none"),  # 0088
        "alcocoden": tuple(p.value for p in PLANETS[:7]),
    },
    "natal/receptions": {  # ADR-0074
        "reception": ("domicile", "exaltation", "mixed"),
        "antiscia": ("antiscion", "contra_antiscion"),
    },
    "natal/lots": {n.value: H_HOUSES for n in EXTRA_LOTS},  # ADR-0073
    "natal/almuten": {"almuten": tuple(p.value for p in PLANETS[:7])},  # ADR-0072
    "natal/peregrine": {"peregrine": tuple(p.value for p in PLANETS[:7])},
    "progressions/lunar_phase": {"phase": tuple(p.value for p in LunarPhaseName)},  # ADR-0071
    "returns/solar": {"ascendant": SIGNS, "sun": H_HOUSES, "moon": H_HOUSES},
    # ADR-0053: dignities, sect, Part of Fortune, Vertex, lunar phase, lunations
    "natal/dignities": {p.value: DIGNITIES for p in PLANETS[:7]}
    | {p.value: OUTER_DIGNITIES for p in PLANETS[7:]},
    "natal/sect": {"chart": tuple(s.value for s in SectName)},
    "natal/fortune": {"fortune": SIGNS + H_HOUSES},
    "natal/vertex": {"vertex": SIGNS + H_HOUSES},
    "natal/lunar_phase": {"phase": tuple(p.value for p in LunarPhaseName)},
    "lunations/in_house": {"new": H_HOUSES, "full": H_HOUSES},
    # ADR-0058..0060: profections, out-of-bounds bodies, asteroids, fixed stars
    "profections/year": {"house": H_HOUSES, "lord": tuple(p.value for p in PLANETS)},
    "profections/month": {"house": H_HOUSES},  # ADR-0076
    "natal/syzygy": {"new": SIGNS, "full": SIGNS},  # ADR-0078
    "planetary_hours/planet": {"planet": tuple(p.value for p in PLANETS[:7])},  # ADR-0077
    "natal/out_of_bounds": {"out_of_bounds": tuple(p.value for p in PLANETS[1:])},
    "natal/asteroids": {a.value: SIGNS + H_HOUSES for a in ASTEROIDS},
    "natal/fixed_stars": {"star": tuple(s.value for s in FixedStar)},
    # ADR-0065: time lords
    "timelords/firdaria": {
        "lord": tuple(p.value for p in (*PLANETS[:7], ChartPoint.NORTH_NODE, ChartPoint.SOUTH_NODE))
    },
    "timelords/releasing": {"sign": SIGNS},
    # ADR-0066: primary directions to the angles
    "directions/angles": {f"{p.value}-{a.value}": FAMILIES for p in PLANETS for a in ANGLES},
    # ADR-0068: aspect patterns
    "natal/patterns": {"pattern": tuple(t.value for t in PatternType)},
    # ADR-0069: void-of-course Moon at birth and as a period
    "natal/void_of_course": {"moon": ("void_of_course",)},
    "void_of_course/sign": {"sign": SIGNS},
    # ADR-0070: planetary returns (the planet in the return houses) and the solar half return
    "returns/planets": {p.value: H_HOUSES for p in PLANETS[2:8]},
    "returns/half_solar": {"sun": H_HOUSES},
    # ADR-0081, ADR-0082: horary considerations, the quesited house, the perfection outcome
    "horary/considerations": {"consideration": tuple(c.value for c in Consideration)},
    "horary/houses": {"house": H_HOUSES},
    "horary/perfection": {"outcome": tuple(o.value for o in Outcome)},
    "ingresses/ascendant": {"ascendant": SIGNS},  # ADR-0085
    "astrocartography/lines": {p.value: ("asc", "dsc", "mc", "ic") for p in PLANETS},  # 0086
}


class CatalogError(Exception):
    """A catalog file is missing, unreadable or does not match SCHEMA."""


@dataclass(frozen=True)
class Catalog:
    language: Language
    entries: dict[tuple[str, str, str], str]  # (file, table, key) -> text

    def text(self, file: str, table: str, key: str) -> str:
        return self.entries[file, table, key]


def load_catalog(language: Language, root: Path = TEXTS_DIR) -> Catalog:
    entries: dict[tuple[str, str, str], str] = {}
    for file, tables in SCHEMA.items():
        path = root / language.value / f"{file}.toml"
        try:
            data = tomllib.loads(path.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise CatalogError(f"{path}: {exc}") from exc
        if set(data) != set(tables):
            raise CatalogError(f"{path}: tables differ from the schema: {sorted(data)}")
        for table, keys in tables.items():
            got = data[table]
            if not isinstance(got, dict) or set(got) != set(keys):
                raise CatalogError(f"{path} [{table}]: keys differ from the schema")
            for key in keys:
                text = got[key]
                if not isinstance(text, str) or not text.strip():
                    raise CatalogError(f"{path} [{table}] {key}: empty text")
                entries[file, table, key] = " ".join(text.split())
    return Catalog(language, entries)


@cache
def catalog(language: Language) -> Catalog:
    """The bundled catalog, read once per process."""
    return load_catalog(language)
