"""Interpretation of transits, synastry, composite, progressions, solar returns (ADR-0048) and
lunations (ADR-0053): picks the catalog texts that match a technique's result."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Protocol

from astroengine.domain import AngleResult, Aspect, ChartPoint, ZodiacPosition
from astroengine.domain import lunations as lun
from astroengine.domain import profections as prof
from astroengine.domain import progressions as prog
from astroengine.domain import synastry as syn
from astroengine.domain import transits as tr
from astroengine.interpretation import vocabulary as v
from astroengine.interpretation.catalog import ANGLES, PLANETS, SLOW, Catalog, Family
from astroengine.interpretation.natal import (
    DECLINATION_FAMILY,
    FAMILY_OF,
    Owner,
    Section,
    SectionKind,
)

_ORDER = {p: i for i, p in enumerate(PLANETS + ANGLES)}
_NATAL_TARGETS = frozenset(PLANETS + ANGLES)


def _major(aspect: Aspect) -> Family | None:
    family = FAMILY_OF.get(aspect.type)
    return None if family is None or family is Family.MINOR else family


def _by_orb(items: Iterable[tuple[float, int, int, Section]]) -> list[Section]:
    return [s for *_, s in sorted(items, key=lambda t: t[:3])]


# --- transits ------------------------------------------------------------------------------


def interpret_transits(result: tr.Transits, catalog: Catalog) -> tuple[Section, ...]:
    """Transiting Jupiter to Pluto in natal houses, then their aspects by increasing orb."""
    houses = {b.point: b.natal_house for b in result.bodies}
    out = [
        Section(
            SectionKind.TRANSIT_IN_HOUSE,
            v.transit_in_house(t, houses[t]),
            catalog.text("transits/in_house", t.value, f"h{houses[t]}"),
            transiting=t,
            house=houses[t],
        )
        for t in SLOW
        if t in houses
    ]
    aspects: list[tuple[float, int, int, Section]] = []
    for a in result.aspects:
        family = _major(a)
        transiting, natal = ChartPoint(a.first), ChartPoint(a.second)
        if family is None or transiting not in SLOW or natal not in _NATAL_TARGETS:
            continue  # Sun to Mars, the Moon, nodes, Chiron and Lilith have no text
        section = Section(
            SectionKind.TRANSIT_ASPECT,
            v.transit_aspect(transiting, a.type, natal),
            catalog.text("transits/aspects", f"{transiting.value}-{natal.value}", family.value),
            transiting=transiting,
            natal=natal,
            aspect=a.type,
            orb=a.orb,
            motion=a.motion,
        )
        aspects.append((a.orb, _ORDER[transiting], _ORDER[natal], section))
    return tuple(out + _by_orb(aspects))


def interpret_transit_events(
    events: Sequence[tr.TransitEvent], catalog: Catalog
) -> tuple[Section, ...]:
    """Texts for the exact aspects of transiting Jupiter to Pluto, in time order. Stations,
    ingresses and faster bodies have no text."""
    out: list[Section] = []
    for e in events:
        if e.kind is not tr.EventKind.ASPECT or e.aspect is None or e.natal_point is None:
            continue
        family = FAMILY_OF.get(e.aspect)
        if (
            family is None
            or family is Family.MINOR
            or e.body not in SLOW
            or e.natal_point not in _NATAL_TARGETS
        ):
            continue
        out.append(
            Section(
                SectionKind.TRANSIT_ASPECT,
                v.transit_aspect(e.body, e.aspect, e.natal_point),
                catalog.text(
                    "transits/aspects", f"{e.body.value}-{e.natal_point.value}", family.value
                ),
                transiting=e.body,
                natal=e.natal_point,
                aspect=e.aspect,
                jd_ut=e.jd_ut,
            )
        )
    return tuple(out)


# --- lunations (ADR-0053) ------------------------------------------------------------------


def interpret_lunations(events: Sequence[lun.Lunation], catalog: Catalog) -> tuple[Section, ...]:
    """One text per new or full moon in a natal house, in time order; quarters have no text."""
    out: list[Section] = []
    for e in events:
        if e.natal_house is None or e.phase not in (lun.LunationPhase.NEW, lun.LunationPhase.FULL):
            continue
        out.append(
            Section(
                SectionKind.LUNATION_IN_HOUSE,
                v.lunation(e.phase.value, e.position.sign, e.natal_house),
                catalog.text("lunations/in_house", e.phase.value, f"h{e.natal_house}"),
                sign=e.position.sign,
                house=e.natal_house,
                jd_ut=e.jd_ut,
                phase=e.phase,
            )
        )
    return tuple(out)


# --- synastry ------------------------------------------------------------------------------


def interpret_synastry(result: syn.Synastry, catalog: Catalog) -> tuple[Section, ...]:
    """Aspects by increasing orb, then parallels and contraparallels between planets by orb
    (when requested, ADR-0059), then the first person's planets in the second's houses, then the
    second's in the first's."""
    aspects: list[tuple[float, int, int, Section]] = []
    for a in result.aspects:
        family = _major(a)
        first, second = ChartPoint(a.first), ChartPoint(a.second)
        if family is None or first not in _ORDER or second not in _ORDER:
            continue
        if first in ANGLES and second in ANGLES:
            continue  # angle pairs have no text
        if first in ANGLES or second in ANGLES:
            planet, angle = (second, first) if first in ANGLES else (first, second)
            text = catalog.text(
                "synastry/angle_aspects", f"{planet.value}-{angle.value}", family.value
            )
        else:
            low, high = sorted((first, second), key=_ORDER.__getitem__)
            text = catalog.text("synastry/aspects", f"{low.value}-{high.value}", family.value)
        section = Section(
            SectionKind.SYNASTRY_ASPECT,
            v.synastry_aspect(first, a.type, second),
            text,
            first=first,
            second=second,
            aspect=a.type,
            orb=a.orb,
        )
        aspects.append((a.orb, _ORDER[first], _ORDER[second], section))
    out = _by_orb(aspects)
    parallels: list[tuple[float, int, int, Section]] = []
    for d in result.declination_aspects:
        first, second = ChartPoint(d.first), ChartPoint(d.second)
        if first not in PLANETS or second not in PLANETS:
            continue  # the synastry catalog has planet pairs only
        low, high = sorted((first, second), key=_ORDER.__getitem__)
        section = Section(
            SectionKind.DECLINATION_ASPECT,
            v.synastry_declination(first, d.type, second),
            catalog.text(
                "synastry/aspects", f"{low.value}-{high.value}", DECLINATION_FAMILY[d.type].value
            ),
            first=first,
            second=second,
            declination_aspect=d.type,
            orb=d.orb,
        )
        parallels.append((d.orb, _ORDER[first], _ORDER[second], section))
    out += _by_orb(parallels)
    for owner, overlays in (
        (Owner.FIRST, result.first_in_second),
        (Owner.SECOND, result.second_in_first),
    ):
        houses = {o.point: o.house for o in overlays}
        out.extend(
            Section(
                SectionKind.SYNASTRY_OVERLAY,
                v.synastry_overlay(p, owner.value, houses[p]),
                catalog.text("synastry/overlays", p.value, f"h{houses[p]}"),
                point=p,
                owner=owner,
                house=houses[p],
            )
            for p in PLANETS
            if p in houses
        )
    return tuple(out)


# --- composite -----------------------------------------------------------------------------


class _Placed(Protocol):
    @property
    def point(self) -> ChartPoint: ...
    @property
    def position(self) -> ZodiacPosition: ...
    @property
    def house(self) -> int: ...


def interpret_composite(
    bodies: Sequence[_Placed],
    angles: Sequence[AngleResult],
    aspects: Sequence[Aspect],
    catalog: Catalog,
) -> tuple[Section, ...]:
    """Midpoint composite or Davison chart, in natal order without balance and node:
    Ascendant and MC signs, each planet in sign then house, aspects between planets by orb."""
    signs = {a.point: a.position.sign for a in angles}
    signs |= {b.point: b.position.sign for b in bodies}
    houses = {b.point: b.house for b in bodies}
    out = [
        Section(
            SectionKind.ANGLE_IN_SIGN,
            v.composite_in_sign(a, signs[a]),
            catalog.text("composite/angle_in_sign", a.value, signs[a].value),
            point=a,
            sign=signs[a],
        )
        for a in ANGLES
    ]
    for p in PLANETS:
        out.append(
            Section(
                SectionKind.BODY_IN_SIGN,
                v.composite_in_sign(p, signs[p]),
                catalog.text("composite/body_in_sign", p.value, signs[p].value),
                point=p,
                sign=signs[p],
            )
        )
        out.append(
            Section(
                SectionKind.BODY_IN_HOUSE,
                v.composite_in_house(p, houses[p]),
                catalog.text("composite/body_in_house", p.value, f"h{houses[p]}"),
                point=p,
                house=houses[p],
            )
        )
    found: list[tuple[float, int, int, Section]] = []
    for a in aspects:
        family = _major(a)
        first, second = ChartPoint(a.first), ChartPoint(a.second)
        if family is None or first not in PLANETS or second not in PLANETS:
            continue
        first, second = sorted((first, second), key=_ORDER.__getitem__)
        section = Section(
            SectionKind.ASPECT,
            v.composite_aspect(first, a.type, second),
            catalog.text("composite/aspects", f"{first.value}-{second.value}", family.value),
            first=first,
            second=second,
            aspect=a.type,
            orb=a.orb,
        )
        found.append((a.orb, _ORDER[first], _ORDER[second], section))
    return tuple(out + _by_orb(found))


# --- progressions and returns --------------------------------------------------------------


def interpret_progressions(result: prog.Progression, catalog: Catalog) -> tuple[Section, ...]:
    """Secondary progressions: progressed Moon in sign and natal house, progressed Sun in sign."""
    bodies = {b.point: b for b in result.bodies}
    moon, sun = bodies[ChartPoint.MOON], bodies[ChartPoint.SUN]
    return (
        Section(
            SectionKind.PROGRESSED_IN_SIGN,
            v.progressed_in_sign(moon.point, moon.position.sign),
            catalog.text("progressions/progressed", "moon", moon.position.sign.value),
            point=moon.point,
            sign=moon.position.sign,
        ),
        Section(
            SectionKind.PROGRESSED_IN_HOUSE,
            v.progressed_in_house(moon.point, moon.house),
            catalog.text("progressions/progressed", "moon", f"h{moon.house}"),
            point=moon.point,
            house=moon.house,
        ),
        Section(
            SectionKind.PROGRESSED_IN_SIGN,
            v.progressed_in_sign(sun.point, sun.position.sign),
            catalog.text("progressions/progressed", "sun", sun.position.sign.value),
            point=sun.point,
            sign=sun.position.sign,
        ),
    )


def interpret_solar_return(
    bodies: Sequence[_Placed], angles: Sequence[AngleResult], catalog: Catalog
) -> tuple[Section, ...]:
    """Return Ascendant in sign, then the return Sun and Moon in the return houses."""
    asc = next(a for a in angles if a.point is ChartPoint.ASCENDANT)
    houses = {b.point: b.house for b in bodies}
    out = [
        Section(
            SectionKind.RETURN_ANGLE_IN_SIGN,
            v.return_angle_in_sign(asc.point, asc.position.sign),
            catalog.text("returns/solar", "ascendant", asc.position.sign.value),
            point=asc.point,
            sign=asc.position.sign,
        )
    ]
    out.extend(
        Section(
            SectionKind.RETURN_IN_HOUSE,
            v.return_in_house(p, houses[p]),
            catalog.text("returns/solar", p.value, f"h{houses[p]}"),
            point=p,
            house=houses[p],
        )
        for p in (ChartPoint.SUN, ChartPoint.MOON)
    )
    return tuple(out)


# --- profections (ADR-0058) ----------------------------------------------------------------


def interpret_profection(p: prof.Profection, catalog: Catalog) -> tuple[Section, ...]:
    """The activated house of the year, then the lord of the year."""
    return (
        Section(
            SectionKind.PROFECTION_HOUSE,
            v.profection_house(p.house, p.sign),
            catalog.text("profections/year", "house", f"h{p.house}"),
            sign=p.sign,
            house=p.house,
        ),
        Section(
            SectionKind.LORD_OF_YEAR,
            v.lord_of_year(p.lord),
            catalog.text("profections/year", "lord", p.lord.value),
            point=p.lord,
            sign=p.lord_body.position.sign,
            house=p.lord_body.house,
        ),
    )
