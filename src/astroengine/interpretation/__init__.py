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
    RULERS,
    BalanceQuality,
    Owner,
    Rulership,
    Section,
    SectionKind,
    interpret,
)
from astroengine.interpretation.techniques import (
    interpret_composite,
    interpret_progressions,
    interpret_solar_return,
    interpret_synastry,
    interpret_transit_events,
    interpret_transits,
)

__all__ = [
    "RULERS",
    "BalanceQuality",
    "Catalog",
    "CatalogError",
    "Family",
    "Language",
    "Owner",
    "Rulership",
    "Section",
    "SectionKind",
    "catalog",
    "interpret",
    "interpret_composite",
    "interpret_progressions",
    "interpret_solar_return",
    "interpret_synastry",
    "interpret_transit_events",
    "interpret_transits",
    "load_catalog",
]
