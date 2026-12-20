"""Version 1 of the public API. Breaking changes go to /v2, never here."""

from fastapi import APIRouter, Depends

from astroengine.api.auth import require_client
from astroengine.api.v1 import (
    astrocartography,
    bundle,
    chart,
    directions,
    drawing,
    eclipses,
    electional,
    ephemeris,
    geo,
    horary,
    ingresses,
    interpretation,
    interpretation_techniques,
    lunations,
    midpoints,
    planetary_hours,
    profections,
    progressed_moon,
    progressions,
    returns,
    riseset,
    synastry,
    timelords,
    transits,
    variants,
    void_of_course,
)

# Every /v1 route needs an API key when authentication is enabled (ADR-0023).
router = APIRouter(prefix="/v1", dependencies=[Depends(require_client)])
for module in (
    geo,
    chart,
    interpretation,
    interpretation_techniques,
    bundle,
    transits,
    progressions,
    progressed_moon,
    returns,
    synastry,
    lunations,
    void_of_course,
    planetary_hours,
    horary,
    electional,
    ingresses,
    astrocartography,
    variants,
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
