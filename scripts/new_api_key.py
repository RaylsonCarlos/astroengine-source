"""Generate an API key for a client (ADR-0023).

Usage: uv run python scripts/new_api_key.py <client_id>

Prints the key, to hand to the client once (it is not stored anywhere), and the
"client_id:sha256" entry to append to ASTROENGINE_API_KEYS (comma-separated).
"""

from __future__ import annotations

import sys

from astroengine.api.auth import digest, new_key
from astroengine.config import parse_api_keys


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    client_id = argv[1]
    key = new_key()
    entry = f"{client_id}:{digest(key)}"
    try:
        parse_api_keys(entry)
    except ValueError:
        print("client_id: 1-64 characters among letters, digits, '_', '.', '-'", file=sys.stderr)
        return 2
    print(f"key (give to the client, shown only now): {key}")
    print(f"ASTROENGINE_API_KEYS entry:               {entry}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
