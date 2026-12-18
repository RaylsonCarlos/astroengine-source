"""Download the Swiss Ephemeris data files (*.se1, sefstars.txt) into the ephemeris directory.

Files are pinned to a specific commit of the official repository and verified by SHA-256,
so builds are reproducible. See docs/llm/references/swiss-ephemeris.md.

Usage: python scripts/fetch_ephemeris.py [target_dir]   (default: data/ephe)
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path

COMMIT = "e28c26536716e03c4530c93d08996e8d1fbb6a23"
BASE_URL = f"https://raw.githubusercontent.com/aloistr/swisseph/{COMMIT}/ephe"

# file name -> sha256. Coverage: 1800-2399 CE.
FILES: dict[str, str] = {
    # planets
    "sepl_18.se1": "9f057b316b1890a7f9340d0bf92db96edbab4939dbcc54762b62f6a70a059eb0",
    # moon
    "semo_18.se1": "1ca07bd67c24374d77226180c20a4f9996cba013697894810518e7eb582ca4f7",
    # main asteroids incl. Chiron
    "seas_18.se1": "911a60ed2d706049dab426c03ebc58978fbef20ffd22f9ad957daa2a721e7d89",
    # fixed stars (optional at runtime)
    "sefstars.txt": "a9e3fbc1ac121f36458e2829848b41913d5d13b90c2b8c905bfb3811cea55599",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        dest = target / name
        if dest.exists() and sha256(dest) == expected:
            print(f"ok       {name}")
            continue
        print(f"download {name}")
        tmp = dest.with_suffix(".part")
        with urllib.request.urlopen(f"{BASE_URL}/{name}", timeout=60) as resp:
            tmp.write_bytes(resp.read())
        actual = sha256(tmp)
        if actual != expected:
            tmp.unlink()
            raise SystemExit(f"checksum mismatch for {name}: {actual} != {expected}")
        tmp.replace(dest)


if __name__ == "__main__":
    fetch(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/ephe"))
