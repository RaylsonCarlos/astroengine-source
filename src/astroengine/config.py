"""Runtime configuration, read from environment variables prefixed with ASTROENGINE_."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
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
    # Application metrics (ADR-0045): "off", "otlp" (standard OTEL_EXPORTER_OTLP_* variables) or
    # "gcp" (Google Cloud's Telemetry API with Application Default Credentials; needs
    # gcp_project and a location in OTEL_RESOURCE_ATTRIBUTES, e.g. cloud.region=<region>).
    metrics: Literal["off", "otlp", "gcp"] = "off"
    # API keys (ADR-0023). "disabled" for local development and self-hosting; the Docker image
    # sets "required", and then at least one key must be configured or startup fails.
    auth: Literal["required", "disabled"] = "disabled"
    # Comma-separated "client_id:sha256_hex" entries, optionally with that client's own rate
    # limit as ":per_minute/burst" (ADR-0031); never the keys themselves.
    # Generate with scripts/new_api_key.py.
    api_keys: str = ""
    # Default token bucket per client, per instance: `rate_limit_burst` requests at once,
    # refilled at `rate_limit_per_minute`.
    rate_limit_per_minute: int = 60
    rate_limit_burst: int = 20
    # Largest accepted request body (ADR-0025). A chart request is well under 2 KiB.
    max_body_bytes: int = 64 * 1024

    @model_validator(mode="after")
    def _check_auth(self) -> Self:
        keys = parse_api_keys(self.api_keys)
        parse_client_limits(self.api_keys)
        if self.auth == "required" and not keys:
            raise ValueError("ASTROENGINE_AUTH=required but ASTROENGINE_API_KEYS is empty")
        if self.rate_limit_per_minute < 1 or self.rate_limit_burst < 1:
            raise ValueError("rate limits must be at least 1")
        if self.metrics == "gcp" and not self.gcp_project:
            raise ValueError("ASTROENGINE_METRICS=gcp needs ASTROENGINE_GCP_PROJECT")
        if self.max_body_bytes < 1024:
            raise ValueError("max_body_bytes must be at least 1024")
        return self

    def key_digests(self) -> dict[str, str] | None:
        """SHA-256 hex digest -> client id; None when authentication is disabled."""
        return parse_api_keys(self.api_keys) if self.auth == "required" else None

    def client_limits(self) -> dict[str, ClientLimit]:
        """Client id -> its own rate limit, for the clients whose entry sets one."""
        return parse_client_limits(self.api_keys) if self.auth == "required" else {}


_CLIENT_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_LIMIT = re.compile(r"^([0-9]{1,7})/([0-9]{1,7})$")
_ENTRY_FORMAT = "ASTROENGINE_API_KEYS entries must be client_id:sha256_hex[:per_minute/burst]"


@dataclass(frozen=True)
class ClientLimit:
    per_minute: int
    burst: int


def _entries(value: str) -> Iterator[tuple[str, str, ClientLimit | None]]:
    """Yield (client_id, digest, limit or None) for each "client:digest[:pm/burst]" entry."""
    for item in filter(None, (part.strip() for part in value.split(","))):
        parts = item.split(":")
        if len(parts) not in (2, 3):
            # Do not echo the entry: it might be a key pasted by mistake.
            raise ValueError(_ENTRY_FORMAT)
        client_id, key_digest = parts[0], parts[1].lower()
        if not _CLIENT_ID.match(client_id) or not _DIGEST.match(key_digest):
            raise ValueError(_ENTRY_FORMAT)
        limit = None
        if len(parts) == 3:
            m = _LIMIT.match(parts[2])
            if not m:
                raise ValueError(_ENTRY_FORMAT)
            limit = ClientLimit(int(m.group(1)), int(m.group(2)))
            if limit.per_minute < 1 or limit.burst < 1:
                raise ValueError(f"rate limits must be at least 1 (client {client_id!r})")
        yield client_id, key_digest, limit


def parse_api_keys(value: str) -> dict[str, str]:
    """Parse the ASTROENGINE_API_KEYS entries into {digest: client_id}. Raises ValueError."""
    result: dict[str, str] = {}
    for client_id, key_digest, _ in _entries(value):
        if key_digest in result:
            raise ValueError(f"duplicate API key digest (client {client_id!r})")
        result[key_digest] = client_id
    return result


def parse_client_limits(value: str) -> dict[str, ClientLimit]:
    """Per-client limits from the ASTROENGINE_API_KEYS entries. A client with several keys
    (e.g. while rotating) may state its limit on any of them, but not two different ones."""
    result: dict[str, ClientLimit] = {}
    for client_id, _, limit in _entries(value):
        if limit is None:
            continue
        if result.setdefault(client_id, limit) != limit:
            raise ValueError(f"conflicting rate limits for client {client_id!r}")
    return result


@lru_cache
def get_settings() -> Settings:
    return Settings()
