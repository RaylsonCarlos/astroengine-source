"""Runtime configuration, read from environment variables prefixed with ASTROENGINE_."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ASTROENGINE_",
        env_file=".env",
        extra="ignore",
        # A key pasted into ASTROENGINE_API_KEYS by mistake must not reach the logs (ADR-0023).
        hide_input_in_errors=True,
    )

    ephe_path: Path = Path("data/ephe")
    # Offline place database built by scripts/build_geodb.py (ADR-0004).
    geodb_path: Path = Path("data/geo/geonames.sqlite")
    # AGPL-3.0 section 13: where network users can obtain the Corresponding Source.
    source_url: str = "https://github.com/RaylsonCarlos/astroengine-source"
    # Logging (ADR-0021): "json" in containers (one object per line), "text" for local runs.
    log_format: Literal["json", "text"] = "text"
    log_level: str = "INFO"
    # Google Cloud project id: when set, log lines carry the request's Cloud Trace id (ADR-0024).
    gcp_project: str | None = None
    # API keys (ADR-0023). "disabled" for local development and self-hosting; the Docker image
    # sets "required", and then at least one key must be configured or startup fails.
    auth: Literal["required", "disabled"] = "disabled"
    # Comma-separated "client_id:sha256_hex" pairs; never the keys themselves.
    # Generate with scripts/new_api_key.py.
    api_keys: str = ""
    # Token bucket per client, per instance: `rate_limit_burst` requests at once, refilled at
    # `rate_limit_per_minute`.
    rate_limit_per_minute: int = 60
    rate_limit_burst: int = 20
    # Largest accepted request body (ADR-0025). A chart request is well under 2 KiB.
    max_body_bytes: int = 64 * 1024

    @model_validator(mode="after")
    def _check_auth(self) -> Self:
        keys = parse_api_keys(self.api_keys)
        if self.auth == "required" and not keys:
            raise ValueError("ASTROENGINE_AUTH=required but ASTROENGINE_API_KEYS is empty")
        if self.rate_limit_per_minute < 1 or self.rate_limit_burst < 1:
            raise ValueError("rate limits must be at least 1")
        if self.max_body_bytes < 1024:
            raise ValueError("max_body_bytes must be at least 1024")
        return self

    def key_digests(self) -> dict[str, str] | None:
        """SHA-256 hex digest -> client id; None when authentication is disabled."""
        return parse_api_keys(self.api_keys) if self.auth == "required" else None


_CLIENT_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")


def parse_api_keys(value: str) -> dict[str, str]:
    """Parse "client_id:sha256_hex,..." into {digest: client_id}. Raises ValueError."""
    result: dict[str, str] = {}
    for item in filter(None, (part.strip() for part in value.split(","))):
        client_id, sep, key_digest = item.partition(":")
        key_digest = key_digest.lower()
        if not sep or not _CLIENT_ID.match(client_id) or not _DIGEST.match(key_digest):
            # Do not echo the entry: it might be a key pasted by mistake.
            raise ValueError("ASTROENGINE_API_KEYS entries must be client_id:sha256_hex")
        if key_digest in result:
            raise ValueError(f"duplicate API key digest (client {client_id!r})")
        result[key_digest] = client_id
    return result


@lru_cache
def get_settings() -> Settings:
    return Settings()
