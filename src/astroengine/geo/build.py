"""Build the offline place database from GeoNames dump files (ADR-0004, ADR-0014).

Schema (``SCHEMA_VERSION``):

- ``places``: one row per GeoNames place, with resolved country and admin1 names.
- ``names``: distinct normalized names (primary, ASCII and alternate); B-tree for exact/prefix.
- ``place_names``: which place carries which name, and whether it is the primary name.
- ``names_fts``: contentless FTS5 over ``names`` (rowid = ``names.id``) for word matches.
- ``meta``: provenance (source URLs, SHA-256, download time) and counts.

Used by ``scripts/build_geodb.py`` (download + build) and by tests (build from a fixture).
"""

from __future__ import annotations

import csv
import sqlite3
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from astroengine.geo.normalize import normalize

SCHEMA_VERSION = "1"

_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE places (
    geoname_id   INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    country_code TEXT NOT NULL,
    country_name TEXT,
    admin1_code  TEXT,
    admin1_name  TEXT,
    admin1_norm  TEXT,
    lat          REAL NOT NULL,
    lon          REAL NOT NULL,
    timezone     TEXT NOT NULL,
    population   INTEGER NOT NULL
);
CREATE INDEX places_country_admin1 ON places (country_code, admin1_code);
CREATE TABLE names (id INTEGER PRIMARY KEY, name_norm TEXT NOT NULL UNIQUE);
CREATE TABLE place_names (
    name_id    INTEGER NOT NULL REFERENCES names (id),
    geoname_id INTEGER NOT NULL REFERENCES places (geoname_id),
    is_primary INTEGER NOT NULL,
    PRIMARY KEY (name_id, geoname_id)
) WITHOUT ROWID;
CREATE VIRTUAL TABLE names_fts USING fts5 (
    name_norm, content='', columnsize=0, detail=none, tokenize='unicode61'
);
"""

# Alternate names longer than this are descriptions or junk, not names a person types.
_MAX_NAME_LEN = 120


@dataclass(frozen=True, slots=True)
class SourceFiles:
    cities: Path  # cities*.txt (tab-separated, no header)
    admin1: Path  # admin1CodesASCII.txt
    countries: Path  # countryInfo.txt


def _rows(path: Path) -> Iterator[list[str]]:
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
            if row and not row[0].startswith("#"):
                yield row


def _countries(path: Path) -> dict[str, str]:
    return {r[0]: r[4] for r in _rows(path) if len(r) > 4}


def _admin1(path: Path) -> dict[str, str]:
    # "BR.30" -> "Pernambuco"
    return {r[0]: r[1] for r in _rows(path) if len(r) > 1}


def build(sources: SourceFiles, out: Path, meta: Mapping[str, str]) -> int:
    """Write a fresh database to ``out`` (replacing it) and return the number of places."""
    countries = _countries(sources.countries)
    admin1 = _admin1(sources.admin1)
    tmp = out.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(tmp)
    try:
        con.executescript(_SCHEMA)
        name_ids: dict[str, int] = {}
        links: dict[tuple[int, int], int] = {}
        count = 0
        for r in _rows(sources.cities):
            geoname_id = int(r[0])
            name, ascii_name, alternates = r[1], r[2], r[3]
            cc, a1 = r[8], r[10]
            admin1_name = admin1.get(f"{cc}.{a1}")
            con.execute(
                "INSERT INTO places VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    geoname_id,
                    name,
                    cc,
                    countries.get(cc),
                    a1 or None,
                    admin1_name,
                    normalize(admin1_name) if admin1_name else None,
                    float(r[4]),
                    float(r[5]),
                    r[17],
                    int(r[14] or 0),
                ),
            )
            count += 1
            candidates = [(name, 1), (ascii_name, 1)]
            candidates += [(a, 0) for a in alternates.split(",") if len(a) <= _MAX_NAME_LEN]
            for raw, is_primary in candidates:
                norm = normalize(raw)
                if not norm:
                    continue
                name_id = name_ids.setdefault(norm, len(name_ids) + 1)
                key = (name_id, geoname_id)
                links[key] = max(links.get(key, 0), is_primary)

        con.executemany("INSERT INTO names VALUES (?, ?)", ((i, n) for n, i in name_ids.items()))
        con.executemany(
            "INSERT INTO names_fts (rowid, name_norm) VALUES (?, ?)",
            ((i, n) for n, i in name_ids.items()),
        )
        con.executemany(
            "INSERT INTO place_names VALUES (?, ?, ?)", ((n, g, p) for (n, g), p in links.items())
        )
        con.executemany(
            "INSERT INTO meta VALUES (?, ?)",
            [
                *meta.items(),
                ("schema_version", SCHEMA_VERSION),
                ("places", str(count)),
                ("names", str(len(name_ids))),
            ],
        )
        con.execute("INSERT INTO names_fts (names_fts) VALUES ('optimize')")
        con.commit()
        con.execute("VACUUM")
    finally:
        con.close()
    tmp.replace(out)
    return count
