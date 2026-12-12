"""Generate an API key for a client (ADR-0023, ADR-0031).

Usage: uv run python scripts/new_api_key.py <client_id> [--limit PER_MINUTE/BURST]

Prints the key, to hand to the client once (it is not stored anywhere), and the
"client_id:sha256[:per_minute/burst]" entry to append to ASTROENGINE_API_KEYS
(comma-separated). Without --limit the client gets the service's default rate limit.
"""

from __future__ import annotations

import sys

from astroengine.api.auth import digest, new_key
from astroengine.config import parse_api_keys, parse_client_limits


def main(argv: list[str]) -> int:
    args = argv[1:]
    limit = None
    if len(args) == 3 and args[1] == "--limit":
        limit = args[2]
        args = args[:1]
    if len(args) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    client_id = args[0]
    key = new_key()
    entry = f"{client_id}:{digest(key)}" + (f":{limit}" if limit else "")
    try:
        parse_api_keys(entry)
        parse_client_limits(entry)
    except ValueError:
        print(
            "client_id: 1-64 characters among letters, digits, '_', '.', '-'; "
            "--limit: two whole numbers of at least 1, as PER_MINUTE/BURST (e.g. 120/40)",
            file=sys.stderr,
        )
        return 2
    print(f"key (give to the client, shown only now): {key}")
    print(f"ASTROENGINE_API_KEYS entry:               {entry}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
