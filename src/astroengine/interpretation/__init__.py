"""Interpretation texts selected from a fixed catalog (ADR-0044). Reads domain results only:
no engine, no FastAPI."""

from astroengine.domain import RULERS, Rulership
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
    Owner,
    Section,
    SectionKind,
    interpret,
)
from astroengine.interpretation.techniques import (
    interpret_composite,
    interpret_directions,
    interpret_firdaria,
    interpret_lunations,
    interpret_profection,
    interpret_progressions,
    interpret_releasing,
    interpret_solar_return,
    interpret_synastry,
    interpret_transit_events,
    interpret_transit_windows,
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
    "interpret_directions",
    "interpret_firdaria",
    "interpret_lunations",
    "interpret_profection",
    "interpret_progressions",
    "interpret_releasing",
    "interpret_solar_return",
    "interpret_synastry",
    "interpret_transit_events",
    "interpret_transit_windows",
    "interpret_transits",
    "load_catalog",
]
