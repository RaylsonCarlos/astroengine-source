"""RFC 7807 problem responses (``application/problem+json``) for typed failures.

Every error the API emits on purpose uses this shape, request validation included (ADR-0019).
"""

from __future__ import annotations

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from astroengine import domain, engine, geo
from astroengine.api.auth import RateLimitedError, UnauthorizedError
from astroengine.api.v1.geo import Candidate
from astroengine.metrics import note_problem
from astroengine.observability import current_request_id

# Problem types are URNs: stable identifiers that need no hosted page.
PROBLEM_TYPE_PREFIX = "urn:astroengine:problem:"

log = logging.getLogger(__name__)


def problem(status: int, slug: str, title: str, detail: str, **extra: object) -> JSONResponse:
    body: dict[str, object] = {
        "type": PROBLEM_TYPE_PREFIX + slug,
        "title": title,
        "status": status,
        "detail": detail,
    }
    note_problem(slug)  # counted per type when the request ends (ADR-0045)
    request_id = current_request_id()
    if request_id:
        body["request_id"] = request_id  # ADR-0021: quote it when reporting a problem
    return JSONResponse(
        jsonable_encoder(body | extra), status_code=status, media_type="application/problem+json"
    )


# Framework errors (unknown path, wrong method, unparseable body, body too large) get stable slugs;
# any other status falls back to its HTTP reason phrase (ADR-0026).
_HTTP_SLUGS = {
    400: ("bad-request", "Bad request"),
    404: ("not-found", "Not found"),
    405: ("method-not-allowed", "Method not allowed"),
    413: ("content-too-large", "Content too large"),
}


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    phrase = HTTPStatus(exc.status_code).phrase
    slug, title = _HTTP_SLUGS.get(exc.status_code, (phrase.lower().replace(" ", "-"), phrase))
    detail = exc.detail if isinstance(exc.detail, str) else phrase
    response = problem(exc.status_code, slug, title, detail)
    for key, value in (exc.headers or {}).items():  # e.g. Allow on 405
        response.headers[key] = value
    return response


async def _invalid_request(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    errors = [
        {
            "loc": list(e.get("loc", ())),
            "msg": e.get("msg", ""),
            "type": e.get("type", ""),
        }
        for e in exc.errors()
    ]
    return problem(
        422,
        "invalid-request",
        "Invalid request",
        f"{len(errors)} invalid field(s); see errors.",
        errors=errors,
    )


async def _geo_unavailable(_: Request, exc: Exception) -> JSONResponse:
    # The cause goes to the log; the client gets a generic message.
    log.error("place database unavailable: %s", exc)
    return problem(
        503,
        "geo-unavailable",
        "Place database unavailable",
        "City names cannot be resolved right now; coordinates still work.",
    )


async def _ambiguous_location(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, geo.AmbiguousLocationError)
    return problem(
        422,
        "ambiguous-location",
        "Ambiguous location",
        f"{len(exc.candidates)} places are named {exc.query!r}. Retry with one geoname_id, "
        "with country/admin1, or with coordinates.",
        candidates=[Candidate.of(p).model_dump() for p in exc.candidates],
    )


async def _location_not_found(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, geo.LocationNotFoundError)
    return problem(
        422,
        "location-not-found",
        "Location not found",
        f"No place matches {exc.query!r}. Names must match exactly (accents and case are "
        "ignored); use /v1/geo/search to find the right one.",
    )


async def _invalid_date(_: Request, exc: Exception) -> JSONResponse:
    return problem(422, "invalid-date", "Date out of range", str(exc))


async def _calculation_failed(_: Request, exc: Exception) -> JSONResponse:
    log.exception("calculation failed", exc_info=exc)
    return problem(500, "calculation-failed", "Calculation failed", str(exc))


async def _range_too_large(_: Request, exc: Exception) -> JSONResponse:
    return problem(422, "range-too-large", "Range too large", str(exc))


async def _unauthorized(_: Request, exc: Exception) -> JSONResponse:
    response = problem(401, "unauthorized", "API key required", str(exc))
    response.headers["WWW-Authenticate"] = "Bearer"
    return response


async def _rate_limited(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RateLimitedError)
    response = problem(
        429,
        "rate-limited",
        "Too many requests",
        f"Rate limit exceeded; retry in {exc.retry_after} s.",
        retry_after=exc.retry_after,
    )
    response.headers["Retry-After"] = str(exc.retry_after)
    return response


def install(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(UnauthorizedError, _unauthorized)
    app.add_exception_handler(RateLimitedError, _rate_limited)
    app.add_exception_handler(geo.GeoUnavailableError, _geo_unavailable)
    app.add_exception_handler(geo.AmbiguousLocationError, _ambiguous_location)
    app.add_exception_handler(geo.LocationNotFoundError, _location_not_found)
    app.add_exception_handler(engine.InvalidDateError, _invalid_date)
    app.add_exception_handler(domain.RangeTooLargeError, _range_too_large)
    app.add_exception_handler(engine.EngineError, _calculation_failed)
