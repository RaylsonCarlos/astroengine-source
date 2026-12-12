"""Rise, set, meridian transits and twilight within a local day (ADR-0041)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from astroengine import engine
from astroengine.engine import Body, GeoPoint, HorizonEvent, Twilight


class Always(StrEnum):
    ABOVE = "above"
    BELOW = "below"


@dataclass(frozen=True, slots=True)
class TwilightTimes:
    dawn: float | None
    dusk: float | None


@dataclass(frozen=True, slots=True)
class RiseSet:
    body: Body
    rise: float | None
    set: float | None
    upper_transit: float | None
    lower_transit: float | None
    always: Always | None
    twilight: dict[Twilight, TwilightTimes] | None  # Sun only


def calc_rise_set(
    start_jd: float,
    end_jd: float,
    bodies: tuple[Body, ...],
    place: GeoPoint,
    *,
    disc_center: bool = False,
    refraction: bool = True,
) -> tuple[RiseSet, ...]:
    """Events in [start_jd, end_jd) for each body, in the order given (ADR-0041)."""

    def first(body: Body, event: HorizonEvent, twilight: Twilight | None = None) -> float | None:
        t = engine.next_horizon_event(
            start_jd,
            body,
            event,
            place,
            disc_center=disc_center,
            refraction=refraction,
            twilight=twilight,
        )
        return t if t is not None and t < end_jd else None

    results: list[RiseSet] = []
    for body in bodies:
        rise, set_ = first(body, HorizonEvent.RISE), first(body, HorizonEvent.SET)
        upper = first(body, HorizonEvent.UPPER_TRANSIT)
        always: Always | None = None
        if rise is None and set_ is None:
            probe = upper if upper is not None else (start_jd + end_jd) / 2.0
            above = engine.apparent_altitude(probe, body, place) > 0.0
            always = Always.ABOVE if above else Always.BELOW
        twilight = None
        if body is Body.SUN:
            twilight = {
                kind: TwilightTimes(
                    first(body, HorizonEvent.RISE, kind), first(body, HorizonEvent.SET, kind)
                )
                for kind in Twilight
            }
        results.append(
            RiseSet(
                body=body,
                rise=rise,
                set=set_,
                upper_transit=upper,
                lower_transit=first(body, HorizonEvent.LOWER_TRANSIT),
                always=always,
                twilight=twilight,
            )
        )
    return tuple(results)
