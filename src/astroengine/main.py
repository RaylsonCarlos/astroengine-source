"""Application factory. Run with: uvicorn astroengine.main:app"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from astroengine import __version__, engine, geo
from astroengine.api import auth, meta, problems, v1
from astroengine.api.middleware import BodySizeLimitMiddleware, RequestContextMiddleware
from astroengine.config import Settings, get_settings
from astroengine.observability import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    # Before uvicorn's first log lines, so all of them share the format (ADR-0021).
    configure_logging(settings.log_format, settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        engine.configure(settings.ephe_path)
        yield

    app = FastAPI(
        title="AstroEngine",
        version=__version__,
        summary="Astrological calculations over HTTP, powered by the Swiss Ephemeris.",
        license_info={
            "name": "AGPL-3.0-or-later",
            "url": "https://www.gnu.org/licenses/agpl-3.0.html",
        },
        openapi_external_docs={"description": "Source code (AGPL)", "url": settings.source_url},
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.placedb = geo.PlaceDb(settings.geodb_path)  # opened lazily, per thread
    app.state.api_keys = settings.key_digests()
    app.state.rate_limiter = auth.RateLimiter(
        settings.rate_limit_per_minute,
        settings.rate_limit_burst,
        limits=settings.client_limits(),
    )
    problems.install(app)
    # The last one added runs first: the body limit sits inside the request context, so a 413
    # still carries a request id and an access-log line.
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(RequestContextMiddleware, gcp_project=settings.gcp_project)
    app.include_router(meta.router)
    app.include_router(v1.router)
    return app


app = create_app()
