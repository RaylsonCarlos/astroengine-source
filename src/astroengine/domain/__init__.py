"""Astrological domain logic (zodiac, aspects, chart assembly).

Pure Python on top of ``astroengine.engine``; must not import ``swisseph`` nor FastAPI.
"""

from astroengine.domain.aspects import (
    DEFAULT_ORBS,
    MAJOR_ASPECTS,
    Aspect,
    AspectClass,
    AspectConfig,
    AspectMotion,
    AspectPoint,
    AspectType,
    find_aspects,
    find_cross_aspects,
)
from astroengine.domain.chart import (
    BODY_POINTS,
    AngleResult,
    BodyResult,
    Chart,
    ChartPoint,
    ChartSettings,
    ChartWarning,
    HousesResult,
    LilithType,
    NodeType,
    Observer,
    aspect_points,
    body_of,
    calc_chart,
    calc_chart_jd,
)
from astroengine.domain.errors import DomainError, RangeTooLargeError
from astroengine.domain.zodiac import Sign, ZodiacPosition, house_of, zodiac_position

__all__ = [
    "BODY_POINTS",
    "DEFAULT_ORBS",
    "MAJOR_ASPECTS",
    "AngleResult",
    "Aspect",
    "AspectClass",
    "AspectConfig",
    "AspectMotion",
    "AspectPoint",
    "AspectType",
    "BodyResult",
    "Chart",
    "ChartPoint",
    "ChartSettings",
    "ChartWarning",
    "DomainError",
    "HousesResult",
    "LilithType",
    "NodeType",
    "Observer",
    "RangeTooLargeError",
    "Sign",
    "ZodiacPosition",
    "aspect_points",
    "body_of",
    "calc_chart",
    "calc_chart_jd",
    "find_aspects",
    "find_cross_aspects",
    "house_of",
    "zodiac_position",
]
