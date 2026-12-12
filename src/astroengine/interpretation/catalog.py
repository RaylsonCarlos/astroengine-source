"""The interpretation catalog: original texts in TOML files, one directory per language
(ADR-0044). Every key must be present; texts are selected, never composed."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from enum import StrEnum
from functools import cache
from itertools import combinations
from pathlib import Path

from astroengine.domain import ChartPoint, Sign

TEXTS_DIR = Path(__file__).parent / "texts"


class Language(StrEnum):
    PT_BR = "pt-BR"


class Family(StrEnum):
    """Aspects share a text per family (ADR-0044)."""

    CONJUNCTION = "conjunction"
    FLOWING = "flowing"  # sextile, trine
    TENSE = "tense"  # square, opposition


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
ELEMENTS = ("fire", "earth", "air", "water")
MODALITIES = ("cardinal", "fixed", "mutable")
HOUSES = tuple(str(h) for h in range(1, 13))
SIGNS = tuple(s.value for s in Sign)
FAMILIES = tuple(f.value for f in Family)

# File name -> table -> keys. The catalog of every language has exactly these entries.
SCHEMA: dict[str, dict[str, tuple[str, ...]]] = {
    "body_in_sign": {p.value: SIGNS for p in PLANETS},
    "angle_in_sign": {a.value: SIGNS for a in ANGLES},
    "body_in_house": {p.value: HOUSES for p in PLANETS},
    "node": {"sign": SIGNS, "house": HOUSES},
    "aspects": {f"{a.value}-{b.value}": FAMILIES for a, b in combinations(PLANETS, 2)},
    "angle_aspects": {f"{p.value}-{a.value}": FAMILIES for p in PLANETS for a in ANGLES},
    "balance": {
        "element_emphasis": ELEMENTS,
        "element_absence": ELEMENTS,
        "modality_emphasis": MODALITIES,
    },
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
