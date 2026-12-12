"""Unversioned operational endpoints: health check and AGPL source offer."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from astroengine import __version__, engine, geo

router = APIRouter(tags=["meta"])


class EngineStatus(BaseModel):
    swisseph_version: str
    mode: engine.EphemerisMode
    ephemeris_files: list[str]
    missing_files: list[str]


class GeoStatus(BaseModel):
    available: bool
    places: int | None = Field(description="Number of places in the database")
    snapshot: str | None = Field(description="Pinned GeoNames snapshot the database was built from")
    downloaded_at: str | None = Field(description="When the GeoNames dump was downloaded (UTC)")
    schema_version: str | None
    tzdb_version: str = Field(description="IANA tzdb release used for local-time resolution")


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    engine: EngineStatus
    geo: GeoStatus


class SourceOffer(BaseModel):
    license: str
    source_url: str
    version: str


@router.get("/health", response_model=Health, summary="Service and engine health")
def health(request: Request) -> Health:
    """`degraded` means data is missing: without the ephemeris files results fall back to the
    lower-precision Moshier ephemeris and Chiron is unavailable; without the place database,
    city names cannot be resolved (coordinates still work)."""
    info = engine.info()
    db: geo.PlaceDb = request.app.state.placedb
    geo_info = db.info()
    places = geo_info.meta.get("places")
    return Health(
        status="degraded" if info.missing_files or not geo_info.available else "ok",
        version=__version__,
        engine=EngineStatus(
            swisseph_version=info.swisseph_version,
            mode=info.mode,
            ephemeris_files=list(info.ephemeris_files),
            missing_files=list(info.missing_files),
        ),
        geo=GeoStatus(
            available=geo_info.available,
            places=int(places) if places else None,
            snapshot=geo_info.meta.get("snapshot"),
            downloaded_at=geo_info.meta.get("downloaded_at"),
            schema_version=geo_info.meta.get("schema_version"),
            tzdb_version=geo.TZDB_VERSION,
        ),
    )


@router.get("/source", response_model=SourceOffer, summary="Where to get this service's source")
def source(request: Request) -> SourceOffer:
    """AGPL-3.0 section 13: users interacting over a network may obtain the source code."""
    return SourceOffer(
        license="AGPL-3.0-or-later",
        source_url=request.app.state.settings.source_url,
        version=__version__,
    )
