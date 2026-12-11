"""Queries over the offline place database built by ``astroengine.geo.build``.

The database is opened read-only and immutable (``mode=ro&immutable=1``), so SQLite never tries
to create journal, WAL or lock files: the image may run on a read-only filesystem (CONTEXT.md).
Connections are per thread because FastAPI runs sync endpoints in a thread pool.
"""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from astroengine.geo.normalize import normalize

MAX_LIMIT = 50
# Search cost bounds (ADR-0025): each FTS prefix term expands to every indexed token it starts,
# so many short or repeated prefixes made one query take ~1 s. Words beyond the cap are ignored;
# a word shorter than MIN_PREFIX_LEN matches whole tokens only. Typing "sao j" still finds
# "São José" through the whole-name prefix branch of the search.
MAX_QUERY_WORDS = 6
MIN_PREFIX_LEN = 2


class GeoError(Exception):
    """Base class for geocoding failures."""


class GeoUnavailableError(GeoError):
    """The place database file is missing or unreadable."""


class LocationNotFoundError(GeoError):
    def __init__(self, query: str) -> None:
        super().__init__(f"no place matches {query!r}")
        self.query = query


class AmbiguousLocationError(GeoError):
    """More than one place matches; never pick one silently (ADR-0007)."""

    def __init__(self, query: str, candidates: tuple[Place, ...]) -> None:
        super().__init__(f"{len(candidates)} places match {query!r}")
        self.query = query
        self.candidates = candidates


class MatchKind(StrEnum):
    """How a search result matched. Results are ranked in declaration order, then by population.

    Primary names (GeoNames ``name``/``asciiname``) rank above alternate names: alternates include
    former names and variants of small places that would otherwise crowd out the obvious answer.
    """

    EXACT = "exact"  # the primary name equals the query
    PREFIX = "prefix"  # the primary name starts with the query
    ALTERNATE_EXACT = "alternate_exact"  # an alternate name (other language, former name...)
    ALTERNATE_PREFIX = "alternate_prefix"
    WORDS = "words"  # every query word starts some word of the primary name
    ALTERNATE_WORDS = "alternate_words"


_RANKED_KINDS = tuple(MatchKind)


@dataclass(frozen=True, slots=True)
class Place:
    geoname_id: int
    name: str
    country: str  # ISO 3166-1 alpha-2
    country_name: str | None
    admin1: str | None  # first-level subdivision name (state, province...)
    admin1_code: str | None  # GeoNames admin1 code (for BR: numeric, e.g. "30" = Pernambuco)
    lat: float
    lon: float
    timezone: str  # IANA zone id
    population: int


@dataclass(frozen=True, slots=True)
class SearchHit:
    place: Place
    match: MatchKind


@dataclass(frozen=True, slots=True)
class GeoDbInfo:
    path: str
    available: bool
    meta: dict[str, str]


_PLACE_COLUMNS = (
    "p.geoname_id, p.name, p.country_code, p.country_name, p.admin1_name, p.admin1_code, "
    "p.lat, p.lon, p.timezone, p.population"
)


def _place(row: tuple[object, ...]) -> Place:
    return Place(*row)  # type: ignore[arg-type]


class PlaceDb:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._local = threading.local()

    def _con(self) -> sqlite3.Connection:
        con: sqlite3.Connection | None = getattr(self._local, "con", None)
        if con is None:
            if not self.path.is_file():
                raise GeoUnavailableError(f"place database not found at {self.path}")
            uri = f"{self.path.resolve().as_uri()}?mode=ro&immutable=1"
            try:
                con = sqlite3.connect(uri, uri=True, check_same_thread=False)
                con.execute("SELECT 1 FROM places LIMIT 1")
            except sqlite3.Error as exc:
                raise GeoUnavailableError(f"cannot read place database: {exc}") from exc
            self._local.con = con
        return con

    def info(self) -> GeoDbInfo:
        try:
            meta = dict(self._con().execute("SELECT key, value FROM meta").fetchall())
        except GeoUnavailableError:
            return GeoDbInfo(str(self.path), available=False, meta={})
        return GeoDbInfo(str(self.path), available=True, meta=meta)

    def by_id(self, geoname_id: int) -> Place:
        row = (
            self._con()
            .execute(f"SELECT {_PLACE_COLUMNS} FROM places p WHERE geoname_id = ?", (geoname_id,))
            .fetchone()
        )
        if row is None:
            raise LocationNotFoundError(f"geoname_id {geoname_id}")
        return _place(row)

    def search(
        self,
        query: str,
        *,
        country: str | None = None,
        admin1: str | None = None,
        limit: int = 10,
    ) -> list[SearchHit]:
        """Candidates for a typed name (autocomplete): exact > prefix > word matches."""
        q = normalize(query)
        if not q:
            return []
        filters, params = _filters(country, admin1)
        words = _fts_words(q)
        sql = f"""
            WITH hits (geoname_id, rank) AS (
                SELECT pn.geoname_id,
                       CASE WHEN n.name_norm = :q THEN 0 ELSE 1 END
                       + CASE WHEN pn.is_primary THEN 0 ELSE 2 END
                FROM names n JOIN place_names pn ON pn.name_id = n.id
                WHERE n.name_norm >= :q AND n.name_norm < :q_end
                UNION ALL
                SELECT pn.geoname_id, CASE WHEN pn.is_primary THEN 4 ELSE 5 END
                FROM names_fts f JOIN place_names pn ON pn.name_id = f.rowid
                WHERE names_fts MATCH :words
            )
            SELECT {_PLACE_COLUMNS}, MIN(h.rank) AS rank
            FROM hits h JOIN places p ON p.geoname_id = h.geoname_id
            WHERE 1 = 1 {filters}
            GROUP BY p.geoname_id
            ORDER BY rank, p.population DESC, p.geoname_id
            LIMIT :limit
        """
        params |= {
            "q": q,
            "q_end": q + "\U0010ffff",
            "words": words,
            "limit": max(1, min(limit, MAX_LIMIT)),
        }
        rows = self._con().execute(sql, params).fetchall()
        return [SearchHit(_place(r[:-1]), _RANKED_KINDS[r[-1]]) for r in rows]

    def resolve(self, city: str, *, country: str | None = None, admin1: str | None = None) -> Place:
        """The single place named ``city``, or an error listing the candidates (ADR-0007).

        Only exact normalized matches count: fuzzy matching here would turn a typo into a chart for
        the wrong town. Candidates are the places whose primary name matches, plus places matched
        by an alternate name that are more populous than every primary match (ADR-0015). Several
        candidates raise ``AmbiguousLocationError`` with all of them, most populous first; none
        raises ``LocationNotFoundError``.
        """
        filters, params = _filters(country, admin1)
        rows = (
            self._con()
            .execute(
                f"""
                SELECT {_PLACE_COLUMNS}, MAX(pn.is_primary)
                FROM names n
                JOIN place_names pn ON pn.name_id = n.id
                JOIN places p ON p.geoname_id = pn.geoname_id
                WHERE n.name_norm = :q {filters}
                GROUP BY p.geoname_id
                ORDER BY p.population DESC, p.geoname_id
                """,
                params | {"q": normalize(city)},
            )
            .fetchall()
        )
        matches = [(_place(r[:-1]), bool(r[-1])) for r in rows]
        floor = max((p.population for p, is_primary in matches if is_primary), default=-1)
        places = tuple(p for p, is_primary in matches if is_primary or p.population > floor)
        if not places:
            raise LocationNotFoundError(city)
        if len(places) > 1:
            raise AmbiguousLocationError(city, places)
        return places[0]


def _fts_words(q: str) -> str:
    """FTS5 MATCH expression for a normalized query (only letters, digits and spaces remain, so
    no FTS syntax can be injected): unique words, at most MAX_QUERY_WORDS, prefix-matched only
    when at least MIN_PREFIX_LEN long."""
    unique = list(dict.fromkeys(q.split()))[:MAX_QUERY_WORDS]
    return " AND ".join(f'"{w}"*' if len(w) >= MIN_PREFIX_LEN else f'"{w}"' for w in unique)


def _filters(country: str | None, admin1: str | None) -> tuple[str, dict[str, object]]:
    """SQL ``AND`` clauses for the optional filters. ``admin1`` matches the code or the name."""
    sql = ""
    params: dict[str, object] = {}
    if country:
        sql += " AND p.country_code = :country"
        params["country"] = country.upper()
    if admin1:
        sql += " AND (p.admin1_code = :admin1 OR p.admin1_norm = :admin1_norm)"
        params |= {"admin1": admin1, "admin1_norm": normalize(admin1)}
    return sql, params
