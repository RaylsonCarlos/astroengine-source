"""Version 1 of the public API. Breaking changes go to /v2, never here."""

from fastapi import APIRouter, Depends

from astroengine.api.auth import require_client
from astroengine.api.v1 import (
    chart,
    directions,
    drawing,
    eclipses,
    ephemeris,
    geo,
    interpretation,
    interpretation_techniques,
    lunations,
    midpoints,
    profections,
    progressions,
    returns,
    riseset,
    synastry,
    timelords,
    transits,
)

# Every /v1 route needs an API key when authentication is enabled (ADR-0023).
router = APIRouter(prefix="/v1", dependencies=[Depends(require_client)])
for module in (
    geo,
    chart,
    interpretation,
    interpretation_techniques,
    transits,
    progressions,
    returns,
    synastry,
    lunations,
    profections,
    midpoints,
    timelords,
    directions,
    ephemeris,
    eclipses,
    riseset,
    drawing,
):
    router.include_router(module.router)
