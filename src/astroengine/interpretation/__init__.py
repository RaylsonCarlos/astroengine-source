"""Interpretation texts selected from a fixed catalog (ADR-0044). Reads domain results only:
no engine, no FastAPI."""

from astroengine.interpretation.catalog import (
    Catalog,
    CatalogError,
    Family,
    Language,
    catalog,
    load_catalog,
)
from astroengine.interpretation.natal import (
    BalanceQuality,
    Section,
    SectionKind,
    interpret,
)

__all__ = [
    "BalanceQuality",
    "Catalog",
    "CatalogError",
    "Family",
    "Language",
    "Section",
    "SectionKind",
    "catalog",
    "interpret",
    "load_catalog",
]
