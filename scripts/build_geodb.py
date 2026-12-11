"""Download the GeoNames dump and build the offline place database (ADR-0004, ADR-0014).

GeoNames republishes its dump daily and keeps no dated archive, so the files cannot be pinned by
checksum like the ephemeris files (ADR-0010). Instead, the SHA-256 of every downloaded file and the
download time are stored in the database's ``meta`` table and reported by ``/health``.

Usage:
    python scripts/build_geodb.py [out]
        Download, then build. Default out: data/geo/geonames.sqlite.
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

BASE_URL = "https://download.geonames.org/export/dump"
CITIES = "cities1000"
FILES = (f"{CITIES}.zip", "admin1CodesASCII.txt", "countryInfo.txt")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(target: Path) -> dict[str, str]:
    meta = {
        "source": "GeoNames (https://www.geonames.org/), CC BY 4.0",
        "downloaded_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    for name in FILES:
        url = f"{BASE_URL}/{name}"
        print(f"download {url}")
        with urllib.request.urlopen(url, timeout=120) as resp:
            (target / name).write_bytes(resp.read())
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
    parser.add_argument("--source-dir", type=Path, help="use local files instead of downloading")
    args = parser.parse_args()

    if args.source_dir:
        meta = {"source": f"local files in {args.source_dir}"}
        count = build(sources_in(args.source_dir), args.out, meta)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            meta = download(Path(tmp))
            count = build(sources_in(Path(tmp)), args.out, meta)
    print(f"built {args.out}: {count} places, {args.out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
