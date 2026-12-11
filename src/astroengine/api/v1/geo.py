"""Place search (ADR-0004, ADR-0007); HTTP caching per ADR-0022."""

from __future__ import annotations

import hashlib
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel, Field

from astroengine import geo

router = APIRouter(prefix="/geo", tags=["geo"])

# Results change only when a new image (place database) is deployed; a day bounds staleness.
SEARCH_CACHE_CONTROL = "private, max-age=86400"


class Candidate(BaseModel):
    """A place, in the shape used by search results and ambiguity errors (ADR-0007)."""

    geoname_id: int = Field(description="GeoNames id; accepted wherever a location is required")
    name: str
    admin1: str | None = Field(description="State, province or other first-level subdivision")
    admin1_code: str | None = Field(description="GeoNames admin1 code (for Brazil: numeric)")
    country: str = Field(description="ISO 3166-1 alpha-2 code")
    country_name: str | None
    lat: float
    lon: float
    timezone: str = Field(description="IANA time zone id")
    population: int

    @classmethod
    def of(cls, place: geo.Place) -> Candidate:
        return cls(
            geoname_id=place.geoname_id,
            name=place.name,
            admin1=place.admin1,
            admin1_code=place.admin1_code,
            country=place.country,
            country_name=place.country_name,
            lat=place.lat,
            lon=place.lon,
            timezone=place.timezone,
            population=place.population,
        )


class SearchResult(Candidate):
    match: geo.MatchKind = Field(description="How the query matched; results are ranked by it")


class SearchResponse(BaseModel):
    results: list[SearchResult]


@router.get("/search", response_model=SearchResponse, summary="Search places by name")
def search(
    request: Request,
    q: Annotated[str, Query(min_length=2, max_length=100, description="Name or its beginning")],
    country: Annotated[
        str | None, Query(pattern=r"^[A-Za-z]{2}$", description="ISO 3166-1 alpha-2 filter")
    ] = None,
    admin1: Annotated[
        str | None,
        Query(max_length=100, description="State/province filter: name or GeoNames admin1 code"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=geo.MAX_LIMIT)] = 10,
    if_none_match: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Response:
    """Accents and case are ignored. Ranking: exact name, prefix, alternate names (other languages,
    former names), then word matches; ties go to the more populous place."""
    db: geo.PlaceDb = request.app.state.placedb
    hits = db.search(q, country=country, admin1=admin1, limit=limit)
    body = SearchResponse(
        results=[SearchResult(**Candidate.of(h.place).model_dump(), match=h.match) for h in hits]
    ).model_dump_json()
    etag = '"' + hashlib.sha256(body.encode()).hexdigest()[:32] + '"'
    headers = {"ETag": etag, "Cache-Control": SEARCH_CACHE_CONTROL}
    if if_none_match and _matches(if_none_match, etag):
        return Response(status_code=304, headers=headers)
    return Response(body, media_type="application/json", headers=headers)


def _matches(if_none_match: str, etag: str) -> bool:
    """RFC 9110 weak comparison, as required for If-None-Match."""
    if if_none_match.strip() == "*":
        return True
    return any(tag.strip().removeprefix("W/") == etag for tag in if_none_match.split(","))
