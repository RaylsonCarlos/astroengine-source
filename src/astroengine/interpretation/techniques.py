"""Interpretation of transits, synastry, composite, progressions, solar returns (ADR-0048) and
lunations (ADR-0053): picks the catalog texts that match a technique's result."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Protocol

from astroengine.domain import (
    AngleResult,
    Aspect,
    AspectType,
    Chart,
    ChartPoint,
    DeclinationAspect,
    DeclinationType,
    Rulership,
    ZodiacPosition,
)
from astroengine.domain import astrocartography as acg
from astroengine.domain import directions as pd
from astroengine.domain import horary as hz
from astroengine.domain import ingresses as ing
from astroengine.domain import lunations as lun
from astroengine.domain import planetary_hours as ph
from astroengine.domain import profections as prof
from astroengine.domain import progressed_moon as pm
from astroengine.domain import progressions as prog
from astroengine.domain import synastry as syn
from astroengine.domain import timelords as tl
from astroengine.domain import transits as tr
from astroengine.domain.void_of_course import VoidPeriod
from astroengine.interpretation import vocabulary as v
from astroengine.interpretation.catalog import ANGLES, PLANETS, SLOW, Catalog, Family
from astroengine.interpretation.natal import (
    DECLINATION_FAMILY,
    FAMILY_OF,
    Owner,
    Section,
    SectionKind,
    void_section,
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
    parallels: list[tuple[float, int, int, Section]] = []
    for d in result.declination_aspects:
        transiting, natal = ChartPoint(d.first), ChartPoint(d.second)
        text = _transit_declination_text(transiting, d.type, natal, catalog)
        if text is None:
            continue
        section = Section(
            SectionKind.TRANSIT_ASPECT,
            v.transit_declination(transiting, d.type, natal),
            text,
            transiting=transiting,
            natal=natal,
            declination_aspect=d.type,
            orb=d.orb,
        )
        parallels.append((d.orb, _ORDER[transiting], _ORDER[natal], section))
    return tuple(out + _by_orb(aspects) + _by_orb(parallels))


def _transit_declination_text(
    transiting: ChartPoint, kind: DeclinationType, natal: ChartPoint, catalog: Catalog
) -> str | None:
    """A transit parallel reads the pair's conjunction text, a contraparallel its tense text
    (as ADR-0059 for the natal chart; ADR-0063). Only planets have declination aspects."""
    if transiting not in SLOW or natal not in PLANETS:
        return None
    family = DECLINATION_FAMILY[kind]
    return catalog.text("transits/aspects", f"{transiting.value}-{natal.value}", family.value)


def interpret_transit_events(
    events: Sequence[tr.TransitEvent], catalog: Catalog
) -> tuple[Section, ...]:
    """Texts for the exact aspects of transiting Jupiter to Pluto, and their exact parallels and
    contraparallels to natal planets (ADR-0063), in time order. Stations, ingresses, star
    conjunctions and faster bodies have no text."""
    out: list[Section] = []
    for e in events:
        declination = tr.DECLINATION_EVENTS.get(e.kind)
        if declination is not None and e.natal_point is not None:
            text = _transit_declination_text(e.body, declination, e.natal_point, catalog)
            if text is not None:
                out.append(
                    Section(
                        SectionKind.TRANSIT_ASPECT,
                        v.transit_declination(e.body, declination, e.natal_point),
                        text,
                        transiting=e.body,
                        natal=e.natal_point,
                        declination_aspect=declination,
                        jd_ut=e.jd_ut,
                    )
                )
            continue
        if e.kind is not tr.EventKind.ASPECT or e.aspect is None or e.natal_point is None:
            continue
        text = _transit_text(e.body, e.aspect, e.natal_point, catalog)
        if text is None:
            continue
        out.append(
            Section(
                SectionKind.TRANSIT_ASPECT,
                v.transit_aspect(e.body, e.aspect, e.natal_point),
                text,
                transiting=e.body,
                natal=e.natal_point,
                aspect=e.aspect,
                jd_ut=e.jd_ut,
            )
        )
    return tuple(out)


def interpret_transit_windows(
    windows: Sequence[tr.TransitWindow], catalog: Catalog
) -> tuple[Section, ...]:
    """One text per window of transiting Jupiter to Pluto, in the windows' order (ADR-0062):
    the pair's transit aspect text, once per window instead of once per exact hit."""
    out: list[Section] = []
    for w in windows:
        text = _transit_text(w.body, w.aspect, w.natal_point, catalog)
        if text is None:
            continue
        out.append(
            Section(
                SectionKind.TRANSIT_WINDOW,
                v.transit_aspect(w.body, w.aspect, w.natal_point),
                text,
                transiting=w.body,
                natal=w.natal_point,
                aspect=w.aspect,
                start_jd=w.start,
                end_jd=w.end,
                exact_jd=w.exact,
                retrograde_passes=w.retrograde_passes,
            )
        )
    return tuple(out)


def _transit_text(
    body: ChartPoint, aspect: AspectType, natal: ChartPoint, catalog: Catalog
) -> str | None:
    """The transit aspect text of a pair (ADR-0048), None when the catalog has none."""
    family = FAMILY_OF.get(aspect)
    if family is None or family is Family.MINOR or body not in SLOW or natal not in _NATAL_TARGETS:
        return None
    return catalog.text("transits/aspects", f"{body.value}-{natal.value}", family.value)


# --- lunations (ADR-0053) ------------------------------------------------------------------


def interpret_void_of_course(
    periods: Sequence[VoidPeriod], catalog: Catalog
) -> tuple[Section, ...]:
    """One text per void period, by the sign the Moon is void in, in time order (ADR-0069)."""
    return tuple(void_section(p, catalog) for p in periods)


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
    declination_aspects: Sequence[DeclinationAspect] = (),
) -> tuple[Section, ...]:
    """Midpoint composite or Davison chart, in natal order without balance and node:
    Ascendant and MC signs, each planet in sign then house, aspects between planets by orb,
    then (Davison, when requested) parallels and contraparallels between planets by orb, read
    through the pair's conjunction or tense text (ADR-0063)."""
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
    parallels: list[tuple[float, int, int, Section]] = []
    for d in declination_aspects:
        first, second = ChartPoint(d.first), ChartPoint(d.second)
        if first not in PLANETS or second not in PLANETS:
            continue
        first, second = sorted((first, second), key=_ORDER.__getitem__)
        section = Section(
            SectionKind.DECLINATION_ASPECT,
            v.composite_declination(first, d.type, second),
            catalog.text(
                "composite/aspects",
                f"{first.value}-{second.value}",
                DECLINATION_FAMILY[d.type].value,
            ),
            first=first,
            second=second,
            declination_aspect=d.type,
            orb=d.orb,
        )
        parallels.append((d.orb, _ORDER[first], _ORDER[second], section))
    return tuple(out + _by_orb(found) + _by_orb(parallels))


# --- progressions and returns --------------------------------------------------------------


def interpret_progressed_moon_timeline(
    events: Sequence[pm.MoonEvent], catalog: Catalog
) -> tuple[Section, ...]:
    """Secondary progressed Moon events in time order (ADR-0071): sign and house ingresses
    reuse the progressed Moon texts; progressed lunar phases have their own."""
    moon = ChartPoint.MOON
    out: list[Section] = []
    for e in events:
        if e.sign is not None:
            out.append(
                Section(
                    SectionKind.PROGRESSED_IN_SIGN,
                    v.progressed_in_sign(moon, e.sign),
                    catalog.text("progressions/progressed", "moon", e.sign.value),
                    point=moon,
                    sign=e.sign,
                    jd_ut=e.jd_ut,
                )
            )
        elif e.house is not None:
            out.append(
                Section(
                    SectionKind.PROGRESSED_IN_HOUSE,
                    v.progressed_in_house(moon, e.house),
                    catalog.text("progressions/progressed", "moon", f"h{e.house}"),
                    point=moon,
                    house=e.house,
                    jd_ut=e.jd_ut,
                )
            )
        elif e.phase is not None:
            out.append(
                Section(
                    SectionKind.PROGRESSED_LUNAR_PHASE,
                    v.progressed_lunar_phase(e.phase),
                    catalog.text("progressions/lunar_phase", "phase", e.phase.value),
                    phase=e.phase,
                    jd_ut=e.jd_ut,
                )
            )
    return tuple(out)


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


def interpret_planet_return(
    planet: ChartPoint, bodies: Sequence[_Placed], catalog: Catalog
) -> tuple[Section, ...]:
    """The returning planet (Mercury to Uranus) in the return houses (ADR-0070)."""
    house = next(b.house for b in bodies if b.point is planet)
    return (
        Section(
            SectionKind.RETURN_IN_HOUSE,
            v.planet_return_in_house(planet, house),
            catalog.text("returns/planets", planet.value, f"h{house}"),
            point=planet,
            house=house,
        ),
    )


def interpret_half_solar_return(bodies: Sequence[_Placed], catalog: Catalog) -> tuple[Section, ...]:
    """The Sun in the houses of the solar half return (ADR-0070)."""
    house = next(b.house for b in bodies if b.point is ChartPoint.SUN)
    return (
        Section(
            SectionKind.RETURN_IN_HOUSE,
            v.half_return_in_house(house),
            catalog.text("returns/half_solar", "sun", f"h{house}"),
            point=ChartPoint.SUN,
            house=house,
        ),
    )


# --- profections (ADR-0058) ----------------------------------------------------------------


def interpret_planetary_hours(
    day: ph.PlanetaryDay, hour: ph.PlanetaryHour | None, catalog: Catalog
) -> tuple[Section, ...]:
    """The day ruler, then the hour in force when one is given (ADR-0077)."""
    out = [
        Section(
            SectionKind.PLANETARY_DAY,
            v.planetary_day(day.day_ruler),
            catalog.text("planetary_hours/planet", "planet", day.day_ruler.value),
            point=day.day_ruler,
            start_jd=day.sunrise,
            end_jd=day.next_sunrise,
        )
    ]
    if hour is not None:
        out.append(
            Section(
                SectionKind.PLANETARY_HOUR,
                v.planetary_hour(hour.number, hour.ruler),
                catalog.text("planetary_hours/planet", "planet", hour.ruler.value),
                point=hour.ruler,
                start_jd=hour.start_jd,
                end_jd=hour.end_jd,
            )
        )
    return tuple(out)


def interpret_profection(
    p: prof.Profection, catalog: Catalog, month: prof.ProfectedMonth | None = None
) -> tuple[Section, ...]:
    """The activated house of the year, then the lord of the year, then the month (ADR-0076)."""
    months = (
        ()
        if month is None
        else (
            Section(
                SectionKind.PROFECTION_MONTH,
                v.profection_month(month.number, month.house, month.sign, month.lord),
                catalog.text("profections/month", "house", f"h{month.house}"),
                point=month.lord,
                sign=month.sign,
                house=month.house,
                start_jd=month.start_jd,
                end_jd=month.end_jd,
            ),
        )
    )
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
        *months,
    )


# --- time lords (ADR-0065) -----------------------------------------------------------------


def interpret_firdaria(f: tl.Firdaria, at_jd: float, catalog: Catalog) -> tuple[Section, ...]:
    """The major period in force at ``at_jd``; its sub-lord is named, with no text of its own."""
    for p in f.periods:
        if p.start_jd <= at_jd < p.end_jd:
            sub = next((s.lord for s in p.sub_periods if s.start_jd <= at_jd < s.end_jd), None)
            return (
                Section(
                    SectionKind.FIRDARIA_PERIOD,
                    v.firdaria_period(p.lord),
                    catalog.text("timelords/firdaria", "lord", p.lord.value),
                    point=p.lord,
                    sub_lord=sub,
                    start_jd=p.start_jd,
                    end_jd=p.end_jd,
                ),
            )
    return ()


def interpret_releasing(
    current: Sequence[tl.ReleasingPeriod], lot: tl.ReleasingLot, catalog: Catalog
) -> tuple[Section, ...]:
    """The level 1 and level 2 periods in force, in that order (deeper levels have no text)."""
    return tuple(
        Section(
            SectionKind.RELEASING_PERIOD,
            v.releasing_period(lot.value, p.level, p.sign),
            catalog.text("timelords/releasing", "sign", p.sign.value),
            sign=p.sign,
            level=p.level,
            lot=lot.value,
            angle_from_fortune=p.angle_from_fortune,
            loosing_of_bond=p.loosing_of_bond,
            start_jd=p.start_jd,
            end_jd=p.end_jd,
        )
        for p in sorted(current, key=lambda p: p.level)
        if p.level <= 2
    )


# --- primary directions (ADR-0066) ---------------------------------------------------------


def interpret_directions(found: Sequence[pd.Direction], catalog: Catalog) -> tuple[Section, ...]:
    """One text per direction of Sun..Pluto to the Ascendant or the MC, by arc; directions to
    other significators have no text."""
    out: list[Section] = []
    for d in found:
        family = FAMILY_OF.get(d.aspect)
        angle = ChartPoint(d.significator) if d.significator in _ANGLE_VALUES else None
        if angle is None or d.promissor not in PLANETS or family in (None, Family.MINOR):
            continue
        out.append(
            Section(
                SectionKind.DIRECTION,
                v.direction(d.promissor, d.aspect, angle, d.motion is pd.Motion.CONVERSE),
                catalog.text(
                    "directions/angles", f"{d.promissor.value}-{angle.value}", family.value
                ),
                aspect=d.aspect,
                promissor=d.promissor,
                significator=angle,
                direction_motion=d.motion.value,
                arc=d.arc,
                age=d.age,
                jd_ut=d.jd,
            )
        )
    return tuple(out)


_ANGLE_VALUES = frozenset(a.value for a in ANGLES)


def interpret_horary(h: hz.Horary, catalog: Catalog) -> tuple[Section, ...]:
    """Each consideration present, then the quesited house and the perfection outcome
    (ADR-0081, ADR-0082)."""
    out = [
        Section(
            SectionKind.HORARY_CONSIDERATION,
            v.horary_consideration(code.value),
            catalog.text("horary/considerations", "consideration", code.value),
            consideration=code.value,
        )
        for code, present in h.considerations
        if present
    ]
    quesited = next((s for s in h.significators if s.role is hz.Role.QUESITED), None)
    if quesited is not None and quesited.house is not None:
        out.append(
            Section(
                SectionKind.HORARY_QUESITED,
                v.horary_quesited(quesited.house, quesited.planet),
                catalog.text("horary/houses", "house", f"h{quesited.house}"),
                house=quesited.house,
                ruler=quesited.planet,
            )
        )
    p = h.perfection
    if p is not None:
        event = next((e for e in p.events if e.kind is p.outcome), None)
        out.append(
            Section(
                SectionKind.HORARY_PERFECTION,
                v.horary_perfection(p.outcome.value, p.first, p.second),
                catalog.text("horary/perfection", "outcome", p.outcome.value),
                first=p.first,
                second=p.second,
                aspect=None if event is None else event.aspect,
                point=None if event is None else event.planet,
                jd_ut=None if event is None else event.jd_ut,
                outcome=p.outcome.value,
            )
        )
    return tuple(out)


def interpret_ingresses(
    pairs: Sequence[tuple[ing.Ingress, Chart]], catalog: Catalog
) -> tuple[Section, ...]:
    """The Ascendant of each ingress chart, with the lord of the year (ADR-0085)."""
    out: list[Section] = []
    for x, chart in pairs:
        asc = next(a for a in chart.angles if a.point is ChartPoint.ASCENDANT).position.sign
        out.append(
            Section(
                SectionKind.INGRESS,
                v.ingress(x.body, x.sign, asc),
                catalog.text("ingresses/ascendant", "ascendant", asc.value),
                point=x.body,
                sign=asc,
                ruler=hz.ruler(asc, Rulership.TRADITIONAL),
                jd_ut=x.jd_ut,
            )
        )
    return tuple(out)


def interpret_astrocartography(
    near: Sequence[acg.NearLine], catalog: Catalog
) -> tuple[Section, ...]:
    """A section per line near the place, nearest first (ADR-0086); the node and Chiron have
    no texts."""
    return tuple(
        Section(
            SectionKind.ASTROCARTOGRAPHY_LINE,
            v.astrocartography_line(x.point, x.angle.value, x.distance_km),
            catalog.text("astrocartography/lines", x.point.value, x.angle.value),
            point=x.point,
            line=x.angle.value,
            distance_km=round(x.distance_km, 1),
        )
        for x in near
        if x.point in PLANETS
    )
