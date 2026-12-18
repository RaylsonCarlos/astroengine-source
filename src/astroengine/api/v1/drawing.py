"""Chart drawings as SVG (ADR-0049): single wheels for the natal, composite and return charts,
bi-wheels for transits, progressions and synastry.

Each request is the technique's request plus the drawing options; each calculation is the
technique endpoint's own. The SVG holds no text from the request.
"""

from __future__ import annotations

import dataclasses
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from pydantic import BaseModel, Field

from astroengine import domain, drawing, engine, geo
from astroengine.api.v1 import chart as chart_api
from astroengine.api.v1 import progressions as progressions_api
from astroengine.api.v1 import returns as returns_api
from astroengine.api.v1 import synastry as synastry_api
from astroengine.api.v1 import transits as transits_api
from astroengine.api.v1.common import (
    Strict,
    WarningOut,
    aspect_settings_fields,
    declination_settings_fields,
    locate,
    moment_at,
    natal,
    natal_extra_settings_fields,
    options_fields,
    warnings_out,
)
from astroengine.domain import progressions as prog
from astroengine.domain import returns as ret
from astroengine.domain import synastry as syn
from astroengine.domain import transits as tr

router = APIRouter(prefix="/drawing", tags=["drawing"])

_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"description": "Invalid request, ambiguous or unknown location, bad date"}
}


class DrawingOptions(Strict):
    theme: drawing.Theme = Field(default=drawing.Theme.LIGHT, description="Color palette")
    size: int = Field(
        default=drawing.DEFAULT_SIZE,
        ge=drawing.MIN_SIZE,
        le=drawing.MAX_SIZE,
        description="Height of the image in pixels; the width is 1.4 times the height with "
        "the legend, equal without it (the image has a viewBox)",
    )
    draw_aspects: bool = Field(default=True, description="Draw aspect lines in the centre")
    legend: bool = Field(
        default=True, description="Draw a legend of the symbols to the right of the wheel"
    )


class DrawingSettings(BaseModel):
    theme: drawing.Theme
    size: int
    draw_aspects: bool
    legend: bool


class DrawingResponse(BaseModel):
    settings: dict[str, Any] = Field(
        description="The technique's settings, defaults included, plus the drawing options"
    )
    svg: str = Field(description="A standalone SVG document (role=img, pt-BR <title>)")
    warnings: list[WarningOut]


def _respond(
    response: Response,
    options: DrawingOptions,
    settings: BaseModel,
    wheel: drawing.Wheel,
    warnings: list[WarningOut],
) -> DrawingResponse:
    response.headers["Cache-Control"] = "no-store"  # birth data (ADR-0022)
    extra = DrawingSettings(
        theme=options.theme,
        size=options.size,
        draw_aspects=options.draw_aspects,
        legend=options.legend,
    )
    return DrawingResponse(
        settings=settings.model_dump(mode="json") | extra.model_dump(mode="json"),
        svg=drawing.render(wheel, options.theme, options.size, options.legend),
        warnings=warnings,
    )


# --- single wheels -------------------------------------------------------------------------


class ChartDrawingRequest(chart_api.ChartRequest, DrawingOptions):
    pass


@router.post(
    "/chart", response_model=DrawingResponse, summary="Natal chart wheel", responses=_ERRORS
)
def chart(
    request: Request,
    response: Response,
    body: Annotated[ChartDrawingRequest, Body(openapi_examples=chart_api.CHART_EXAMPLES)],
) -> DrawingResponse:
    """The natal chart of /v1/chart as a wheel: Ascendant at 9 o'clock, houses, points with
    degree and minute, aspect lines colored by family (minor aspects dashed)."""
    settings = body.natal_settings()
    n = natal(request, body, settings)
    c = n.chart
    wheel = drawing.single(
        drawing.TITLES["chart"],
        c.bodies,
        c.angles,
        c.houses,
        c.aspects,
        body.draw_aspects,
        factors=c.factors,
    )
    return _respond(
        response,
        body,
        chart_api.Settings(
            **options_fields(settings),
            **aspect_settings_fields(settings.aspects),
            **natal_extra_settings_fields(settings),
        ),
        wheel,
        warnings_out((n.resolved,), c.warnings),
    )


class CompositeDrawingRequest(synastry_api.CompositeRequest, DrawingOptions):
    pass


@router.post(
    "/composite", response_model=DrawingResponse, summary="Composite chart wheel", responses=_ERRORS
)
def composite(
    request: Request,
    response: Response,
    body: Annotated[
        CompositeDrawingRequest, Body(openapi_examples=synastry_api.COMPOSITE_EXAMPLES)
    ],
) -> DrawingResponse:
    """The midpoint composite (default) or Davison chart of /v1/composite as a wheel."""
    c = synastry_api.calc_composite(request, body)
    if c.midpoint is not None:
        m = c.midpoint
        wheel = drawing.single(
            drawing.TITLES["composite"],
            m.bodies,
            m.angles,
            m.houses,
            m.aspects,
            body.draw_aspects,
            factors=m.factors,
        )
    else:
        assert c.davison is not None
        d = c.davison[1]
        wheel = drawing.single(
            drawing.TITLES["davison"],
            d.bodies,
            d.angles,
            d.houses,
            d.aspects,
            body.draw_aspects,
            factors=d.factors,
        )
    return _respond(response, body, c.settings_out(), wheel, c.warnings())


class ReturnsDrawingRequest(returns_api.ReturnsRequest, DrawingOptions):
    pass


@router.post(
    "/returns", response_model=DrawingResponse, summary="Return chart wheel", responses=_ERRORS
)
def returns(
    request: Request,
    response: Response,
    body: Annotated[ReturnsDrawingRequest, Body(openapi_examples=returns_api.EXAMPLES)],
) -> DrawingResponse:
    """The solar (default) or lunar return chart of /v1/returns as a wheel."""
    config = body.aspect_config()
    settings = body.chart_settings(config)
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    after = geo.resolve_local_time(body.after, located.zone)
    jd = ret.find_return(n.chart, body.body, engine.julian_day_ut(after.utc), located.point)
    c = domain.calc_chart_jd(jd, located.point, settings)
    title = drawing.TITLES[f"{'solar' if body.body is ret.ReturnBody.SUN else 'lunar'}_return"]
    return _respond(
        response,
        body,
        returns_api.ReturnSettings(
            **options_fields(settings), **aspect_settings_fields(config), body=body.body
        ),
        drawing.single(
            title, c.bodies, c.angles, c.houses, c.aspects, body.draw_aspects, factors=c.factors
        ),
        warnings_out((n.resolved, after), (*n.chart.warnings, *c.warnings)),
    )


# --- bi-wheels -----------------------------------------------------------------------------


class TransitsDrawingRequest(transits_api.TransitsRequest, DrawingOptions):
    pass


@router.post(
    "/transits", response_model=DrawingResponse, summary="Transits bi-wheel", responses=_ERRORS
)
def transits(
    request: Request,
    response: Response,
    body: Annotated[TransitsDrawingRequest, Body(openapi_examples=transits_api.EXAMPLES)],
) -> DrawingResponse:
    """The natal chart inside, the transiting bodies of /v1/transits outside, and the aspects
    between them."""
    config = body.aspect_config()
    settings = body.chart_settings()
    n = natal(request, body.natal, settings)
    located, resolved, jd = moment_at(request, body.transit, n.located)
    result = tr.calc_transits(n.chart, jd, located.point, config)
    c = n.chart
    wheel = drawing.biwheel(
        drawing.TITLES["transits"],
        c.bodies,
        c.angles,
        c.houses,
        result.bodies,
        (),
        result.aspects,
        first_is_outer=True,
        draw_aspects=body.draw_aspects,
        factors=c.factors,
    )
    return _respond(
        response,
        body,
        transits_api.TransitSettings(**options_fields(settings), **aspect_settings_fields(config)),
        wheel,
        warnings_out((n.resolved, resolved), (*c.warnings, *result.warnings)),
    )


class ProgressionsDrawingRequest(progressions_api.ProgressionsRequest, DrawingOptions):
    pass


@router.post(
    "/progressions",
    response_model=DrawingResponse,
    summary="Progressions bi-wheel",
    responses=_ERRORS,
)
def progressions(
    request: Request,
    response: Response,
    body: Annotated[ProgressionsDrawingRequest, Body(openapi_examples=progressions_api.EXAMPLES)],
) -> DrawingResponse:
    """The natal chart inside, the progressed (or solar-arc directed) chart of /v1/progressions
    outside, and the aspects between them."""
    config = body.aspect_config()
    settings = body.chart_settings()
    n = natal(request, body.natal, settings)
    located = n.located if body.location is None else locate(request, body.location)
    resolved = geo.resolve_local_time(body.date, located.zone)
    angles = body.progressed_angles or prog.ProgressedAngles.SOLAR_ARC
    p = prog.calc_progressions(
        n.chart, n.located.point, engine.julian_day_ut(resolved.utc), body.method, angles, config
    )
    c = n.chart
    solar_arc = body.method is prog.ProgressionMethod.SOLAR_ARC
    wheel = drawing.biwheel(
        drawing.TITLES["solar_arc" if solar_arc else "progressions"],
        c.bodies,
        c.angles,
        c.houses,
        p.bodies,
        p.angles,
        p.aspects,
        first_is_outer=True,
        draw_aspects=body.draw_aspects,
        factors=c.factors,
    )
    return _respond(
        response,
        body,
        progressions_api.ProgressionSettings(
            **options_fields(settings),
            **aspect_settings_fields(config),
            method=body.method,
            progressed_angles=p.angles_method,
        ),
        wheel,
        warnings_out((n.resolved, resolved), (*c.warnings, *p.warnings)),
    )


class SynastryDrawingRequest(synastry_api.SynastryRequest, DrawingOptions):
    pass


@router.post(
    "/synastry", response_model=DrawingResponse, summary="Synastry bi-wheel", responses=_ERRORS
)
def synastry(
    request: Request,
    response: Response,
    body: Annotated[
        SynastryDrawingRequest,
        Body(openapi_examples={"pair": {"summary": "Two births", "value": synastry_api.PAIR}}),
    ],
) -> DrawingResponse:
    """The first person's chart inside, the second person's points outside (in the first
    person's houses), and the aspects of /v1/synastry between them."""
    config = body.aspect_config()
    settings = body.with_declinations(body.chart_settings(config))
    a, b = natal(request, body.first, settings), natal(request, body.second, settings)
    result = syn.calc_synastry(a.chart, b.chart, config)
    wheel = drawing.biwheel(
        drawing.TITLES["synastry"],
        a.chart.bodies,
        a.chart.angles,
        a.chart.houses,
        b.chart.bodies,
        b.chart.angles,
        result.aspects,
        first_is_outer=False,
        draw_aspects=body.draw_aspects,
        factors=a.chart.factors,
    )
    houses: dict[str, int] = {o.point: o.house for o in result.second_in_first}
    assert wheel.outer is not None
    wheel = dataclasses.replace(
        wheel,
        outer=tuple(dataclasses.replace(p, house=houses.get(p.point)) for p in wheel.outer),
    )
    return _respond(
        response,
        body,
        synastry_api.PairSettings(
            **options_fields(settings),
            **aspect_settings_fields(config),
            **declination_settings_fields(settings),
        ),
        wheel,
        warnings_out((a.resolved, b.resolved), (*a.chart.warnings, *b.chart.warnings)),
    )
