"""Void-of-course Moon periods and their texts (ADR-0069)."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Self

from fastapi import APIRouter, Header, Query, Response
from pydantic import BaseModel, Field, field_validator, model_validator

from astroengine import engine, geo, interpretation
from astroengine.api.v1.common import (
    Strict,
    VoidPeriodOut,
    WarningOut,
    cached_json,
    check_year,
    utc_moment,
    warnings_out,
)
from astroengine.api.v1.interpretation import SectionOut
from astroengine.domain import void_of_course as vc
from astroengine.engine import Ayanamsa, CalcOptions, Zodiac

router = APIRouter(tags=["void of course"])


class VoidQuery(Strict):
    start: dt.datetime = Field(description="ISO 8601; naive is UTC", examples=["2027-01-01"])
    end: dt.datetime = Field(description="Not before start; at most 3660 days later")
    void_definition: vc.VoidDefinition = Field(
        default=vc.VoidDefinition.MODERN,
        description="modern (Sun to Pluto) or traditional (Sun to Saturn)",
    )
    zodiac: Zodiac = Zodiac.TROPICAL
    ayanamsa: Ayanamsa | None = Field(default=None, description="Sidereal only; default lahiri")
    timezone: str | None = Field(
        default=None,
        description="IANA time zone for the local times returned, e.g. America/Sao_Paulo",
        examples=["America/Sao_Paulo"],
    )

    @field_validator("start", "end")
    @classmethod
    def _supported_year(cls, value: dt.datetime) -> dt.datetime:
        return check_year(value)

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                geo.zone(value)
            except geo.UnknownTimezoneError:
                raise ValueError(f"unknown time zone: {value}") from None
        return value

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.ayanamsa is not None and self.zodiac is not Zodiac.SIDEREAL:
            raise ValueError("ayanamsa requires zodiac 'sidereal'")
        if utc_moment(self.end) < utc_moment(self.start):
            raise ValueError("end must not be before start")
        return self

    def run(self) -> tuple[tuple[vc.VoidPeriod, ...], list[WarningOut]]:
        options = CalcOptions(zodiac=self.zodiac, ayanamsa=self.ayanamsa or Ayanamsa.LAHIRI)
        start = engine.julian_day_ut(utc_moment(self.start))
        end = engine.julian_day_ut(utc_moment(self.end))
        periods, warnings = vc.find_void_periods(start, end, self.void_definition, options)
        return periods, warnings_out((), warnings)

    def settings(self) -> VoidSettings:
        return VoidSettings(
            void_definition=self.void_definition,
            zodiac=self.zodiac,
            ayanamsa=(self.ayanamsa or Ayanamsa.LAHIRI) if self.zodiac is Zodiac.SIDEREAL else None,
            timezone=self.timezone,
        )


class VoidSettings(BaseModel):
    void_definition: vc.VoidDefinition
    zodiac: Zodiac
    ayanamsa: Ayanamsa | None
    timezone: str | None


class VoidResponse(BaseModel):
    settings: VoidSettings
    periods: list[VoidPeriodOut]
    warnings: list[WarningOut]


@router.get("/void-of-course", response_model=VoidResponse, summary="Void-of-course Moon periods")
def void_of_course(
    query: Annotated[VoidQuery, Query()],
    if_none_match: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Response:
    """Every period from the Moon's last exact Ptolemaic aspect in a sign to its ingress into
    the next sign that overlaps `start`..`end`, listed whole (the first may begin before
    `start`). Geocentric; times to about one second."""
    periods, warnings = query.run()
    body = VoidResponse(
        settings=query.settings(),
        periods=[VoidPeriodOut.of(p, query.timezone) for p in periods],
        warnings=warnings,
    )
    return cached_json(body, if_none_match)


class VoidInterpretationQuery(VoidQuery):
    language: interpretation.Language = Field(
        default=interpretation.Language.PT_BR, description="Language of the texts"
    )


class VoidInterpretationSettings(VoidSettings):
    language: interpretation.Language


class VoidInterpretationResponse(BaseModel):
    settings: VoidInterpretationSettings
    sections: list[SectionOut]
    warnings: list[WarningOut]


@router.get(
    "/interpretation/void-of-course",
    response_model=VoidInterpretationResponse,
    summary="Texts for the void-of-course Moon periods",
)
def interpret_void_of_course(
    query: Annotated[VoidInterpretationQuery, Query()],
    if_none_match: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> Response:
    """One `void_of_course` section per period of `GET /v1/void-of-course`, with a text for the
    sign the Moon is void in. Texts describe the period, never an outcome."""
    periods, warnings = query.run()
    sections = interpretation.interpret_void_of_course(
        periods, interpretation.catalog(query.language)
    )
    body = VoidInterpretationResponse(
        settings=VoidInterpretationSettings(
            **query.settings().model_dump(), language=query.language
        ),
        sections=[SectionOut.of(s, query.timezone) for s in sections],
        warnings=warnings,
    )
    return cached_json(body, if_none_match, exclude_none=True)
