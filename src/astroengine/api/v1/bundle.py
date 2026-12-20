"""Report bundles (ADR-0091): one request returns what a report needs for one technique, the
calculation, the interpretation texts and the drawing, each part equal to what its own endpoint
returns for the same request.

Each part is computed by its endpoint's own function on a request built from the bundle's, so
the parts cannot drift from the standalone routes. The aspects default to the five majors, the
interpretation's default, and are passed explicitly to the calculation and the drawing so all
three parts read the same aspects.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from astroengine.api.v1 import chart as chart_api
from astroengine.api.v1 import drawing as drawing_api
from astroengine.api.v1 import interpretation as interpretation_api
from astroengine.api.v1 import interpretation_techniques as techniques_api
from astroengine.api.v1 import returns as returns_api
from astroengine.api.v1 import synastry as synastry_api
from astroengine.api.v1.common import AspectOptions, Strict

__all__ = [
    "NatalBundleRequest",
    "NatalBundleResponse",
    "ReturnsBundleRequest",
    "ReturnsBundleResponse",
    "SynastryBundleRequest",
    "SynastryBundleResponse",
    "router",
]

router = APIRouter(prefix="/bundle", tags=["bundle"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"description": "Invalid request, ambiguous or unknown location, bad date"}
}
_NO_STORE = "no-store"  # birth data (ADR-0022)


def _part[M: Strict](cls: type[M], body: AspectOptions) -> M:
    """The request of one part: the bundle's fields that ``cls`` knows, as the client sent
    them, with the bundle's aspects made explicit."""
    data = body.model_dump(include=set(cls.model_fields), exclude_unset=True)
    data["aspects"] = list(body.selected_aspects())
    return cls.model_validate(data)


def _json(parts: dict[str, Any]) -> Response:
    return JSONResponse(parts, headers={"Cache-Control": _NO_STORE})


# --- natal ---------------------------------------------------------------------------------


class NatalBundleRequest(interpretation_api.InterpretationRequest, drawing_api.DrawingOptions):
    """The /v1/interpretation request plus the drawing options."""


class NatalBundleResponse(BaseModel):
    chart: chart_api.ChartResponse
    interpretation: interpretation_api.InterpretationResponse
    drawing: drawing_api.DrawingResponse


@router.post(
    "/natal",
    response_model=NatalBundleResponse,
    summary="Natal report bundle: chart, interpretation and wheel",
    responses=_ERRORS,
)
def natal(
    request: Request,
    response: Response,
    body: Annotated[
        NatalBundleRequest,
        Body(openapi_examples=interpretation_api.INTERPRETATION_EXAMPLES),
    ],
) -> Response:
    """`chart` is /v1/chart, `interpretation` is /v1/interpretation and `drawing` is
    /v1/drawing/chart for the same birth and options. Aspects default to the five majors in all
    three parts (/v1/chart alone defaults to every aspect)."""
    c = chart_api.chart(request, response, _part(chart_api.ChartRequest, body))
    i = interpretation_api.interpret(
        request, response, _part(interpretation_api.InterpretationRequest, body)
    )
    d = drawing_api.chart(request, response, _part(drawing_api.ChartDrawingRequest, body))
    return _json(
        {
            "chart": c.model_dump(mode="json"),
            "interpretation": i.model_dump(mode="json", exclude_none=True),
            "drawing": d.model_dump(mode="json"),
        }
    )


# --- returns -------------------------------------------------------------------------------


class ReturnsBundleRequest(techniques_api.ReturnsInterpretationRequest, drawing_api.DrawingOptions):
    """The /v1/interpretation/returns request plus the drawing options: solar (the default),
    half solar and Mercury to Uranus returns; lunar returns have no texts."""


class ReturnsBundleResponse(BaseModel):
    returns: returns_api.ReturnsResponse
    interpretation: techniques_api.ReturnsInterpretationResponse
    drawing: drawing_api.DrawingResponse


@router.post(
    "/returns",
    response_model=ReturnsBundleResponse,
    summary="Return report bundle: return chart, interpretation and wheel",
    responses=_ERRORS,
)
def returns(
    request: Request,
    response: Response,
    body: Annotated[ReturnsBundleRequest, Body(openapi_examples=returns_api.EXAMPLES)],
) -> Response:
    """`returns` is /v1/returns, `interpretation` is /v1/interpretation/returns and `drawing`
    is /v1/drawing/returns for the same request. Aspects default to the five majors in all
    three parts (/v1/returns alone defaults to every aspect)."""
    r = returns_api.returns(request, response, _part(returns_api.ReturnsRequest, body))
    i = techniques_api.returns(
        request, response, _part(techniques_api.ReturnsInterpretationRequest, body)
    )
    d = drawing_api.returns(request, response, _part(drawing_api.ReturnsDrawingRequest, body))
    return _json(
        {
            "returns": r.model_dump(mode="json", by_alias=True),
            "interpretation": i.model_dump(mode="json", by_alias=True, exclude_none=True),
            "drawing": d.model_dump(mode="json"),
        }
    )


# --- synastry ------------------------------------------------------------------------------


class SynastryBundleRequest(
    techniques_api.SynastryInterpretationRequest, drawing_api.DrawingOptions
):
    """The /v1/interpretation/synastry request plus the drawing options."""


class SynastryBundleResponse(BaseModel):
    synastry: synastry_api.SynastryResponse
    interpretation: techniques_api.SynastryInterpretationResponse
    drawing: drawing_api.DrawingResponse


@router.post(
    "/synastry",
    response_model=SynastryBundleResponse,
    summary="Synastry report bundle: aspects and overlays, interpretation and bi-wheel",
    responses=_ERRORS,
)
def synastry(
    request: Request,
    response: Response,
    body: Annotated[
        SynastryBundleRequest,
        Body(openapi_examples={"pair": {"summary": "Two births", "value": synastry_api.PAIR}}),
    ],
) -> Response:
    """`synastry` is /v1/synastry, `interpretation` is /v1/interpretation/synastry and
    `drawing` is /v1/drawing/synastry for the same pair. Aspects default to the five majors in
    all three parts (/v1/synastry alone defaults to every aspect)."""
    s = synastry_api.synastry(request, response, _part(synastry_api.SynastryRequest, body))
    i = techniques_api.synastry(
        request, response, _part(techniques_api.SynastryInterpretationRequest, body)
    )
    d = drawing_api.synastry(request, response, _part(drawing_api.SynastryDrawingRequest, body))
    return _json(
        {
            "synastry": s.model_dump(mode="json"),
            "interpretation": i.model_dump(mode="json", exclude_none=True),
            "drawing": d.model_dump(mode="json"),
        }
    )
