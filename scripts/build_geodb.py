"""Download GeoNames data and build the offline place database (ADR-0004, ADR-0032).

GeoNames republishes its dump daily and keeps no dated archive, so a snapshot of the three files
is kept, unmodified, as a release of the public source repository and pinned here by SHA-256
(like the ephemeris files, ADR-0010): every build of a version gets the same places. Provenance
(snapshot, URLs, SHA-256, original download time) goes to the database's ``meta`` table and
``/health``.

Usage:
    python scripts/build_geodb.py [out]
        Download the pinned snapshot, verify it, then build. Default out:
        data/geo/geonames.sqlite.
    python scripts/build_geodb.py [out] --latest
        Download today's files from GeoNames instead (not reproducible).
    python scripts/build_geodb.py [out] --source-dir DIR
        Build from files already in DIR, without network: cities1000.txt (or .zip),
        admin1CodesASCII.txt, countryInfo.txt.
"""

from __future__ import annotations

import argparse
import hashlib
import tempfile
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from astroengine.geo.build import SourceFiles, build

LATEST_URL = "https://download.geonames.org/export/dump"
CITIES = "cities1000"
FILES = (f"{CITIES}.zip", "admin1CodesASCII.txt", "countryInfo.txt")
SOURCE = "GeoNames (https://www.geonames.org/), CC BY 4.0"

# --- snapshot (written by the release tooling) ---
SNAPSHOT = "2026-12-12"
SNAPSHOT_DOWNLOADED_AT = "2026-12-12T04:23:57+00:00"
SNAPSHOT_URL = (
    "https://github.com/RaylsonCarlos/astroengine-source/releases/download/geonames-2026-12-12"
)
SNAPSHOT_FILES = {
    "cities1000.zip": "8145ab65fd9f63035857cfb7e0b4085981ba88cd4cddaf51bb0bd3a1e18e642e",
    "admin1CodesASCII.txt": "2e4867f5397acb056ea26377601b57af37cb4c81399770225018e9e439e91ad3",
    "countryInfo.txt": "79f8f59ea01cbb40438bf1856dd6c2ff201f03f8fc72d0530b2646aaf603ef04",
}
# --- end snapshot ---


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(url: str, dest: Path) -> None:
    print(f"download {url}")
    with urllib.request.urlopen(url, timeout=120) as resp:
        dest.write_bytes(resp.read())


def download_snapshot(target: Path) -> dict[str, str]:
    meta = {"source": SOURCE, "snapshot": SNAPSHOT, "downloaded_at": SNAPSHOT_DOWNLOADED_AT}
    for name, expected in SNAPSHOT_FILES.items():
        url = f"{SNAPSHOT_URL}/{name}"
        fetch(url, target / name)
        actual = sha256(target / name)
        if actual != expected:
            raise SystemExit(f"checksum mismatch for {name}: {actual} != {expected}")
        meta[f"sha256:{name}"] = actual
        meta[f"url:{name}"] = url
    return meta


def download_latest(target: Path) -> dict[str, str]:
    meta = {
        "source": SOURCE,
        "downloaded_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    for name in FILES:
        url = f"{LATEST_URL}/{name}"
        fetch(url, target / name)
        meta[f"sha256:{name}"] = sha256(target / name)
        meta[f"url:{name}"] = url
    return meta


def sources_in(directory: Path) -> SourceFiles:
    cities = directory / f"{CITIES}.txt"
    archive = directory / f"{CITIES}.zip"
    if not cities.exists() and archive.exists():
        with zipfile.ZipFile(archive) as z:
            z.extract(cities.name, directory)
    return SourceFiles(
        cities=cities,
        admin1=directory / "admin1CodesASCII.txt",
        countries=directory / "countryInfo.txt",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", nargs="?", type=Path, default=Path("data/geo/geonames.sqlite"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--source-dir", type=Path, help="use local files instead of downloading")
    group.add_argument("--latest", action="store_true", help="today's files, not the snapshot")
    args = parser.parse_args()

    if args.source_dir:
        meta = {"source": f"local files in {args.source_dir}"}
        count = build(sources_in(args.source_dir), args.out, meta)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            meta = download_latest(Path(tmp)) if args.latest else download_snapshot(Path(tmp))
            count = build(sources_in(Path(tmp)), args.out, meta)
    print(f"built {args.out}: {count} places, {args.out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
