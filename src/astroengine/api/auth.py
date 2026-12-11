"""API keys and per-client rate limiting for /v1 (ADR-0023).

Keys are bearer tokens; the service stores only their SHA-256 digests, each labeled with a client
id. Limits are token buckets kept in this process's memory: on a platform that runs several
instances, the effective limit is the configured one times the number of instances.
"""

from __future__ import annotations

import hashlib
import math
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

KEY_PREFIX = "ae_"


class UnauthorizedError(Exception):
    """Missing or unknown API key."""


class RateLimitedError(Exception):
    def __init__(self, client_id: str, retry_after: int) -> None:
        super().__init__(f"rate limit exceeded for {client_id}")
        self.client_id = client_id
        self.retry_after = retry_after


def new_key() -> str:
    """A fresh API key: prefix plus 256 random bits, URL-safe."""
    return KEY_PREFIX + secrets.token_urlsafe(32)


def digest(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


@dataclass
class _Bucket:
    tokens: float
    updated: float


class RateLimiter:
    """Token bucket per client: `burst` requests at once, refilled at `per_minute`."""

    def __init__(
        self, per_minute: int, burst: int, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.rate = per_minute / 60.0
        self.burst = float(burst)
        self.clock = clock
        # Only authenticated clients get buckets, so the map is bounded by the configured keys.
        self._buckets: dict[str, _Bucket] = {}

    def acquire(self, client_id: str) -> int | None:
        """Take one token. None when allowed, else whole seconds until a token is available.

        Called only from the event loop (async dependency), so no lock is needed.
        """
        now = self.clock()
        b = self._buckets.get(client_id)
        if b is None:
            b = self._buckets[client_id] = _Bucket(self.burst, now)
        b.tokens = min(self.burst, b.tokens + (now - b.updated) * self.rate)
        b.updated = now
        if b.tokens >= 1.0:
            b.tokens -= 1.0
            return None
        return max(1, math.ceil((1.0 - b.tokens) / self.rate))


_bearer = HTTPBearer(
    auto_error=False,
    scheme_name="ApiKey",
    description="API key sent as `Authorization: Bearer ae_...`.",
)


async def require_client(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str | None:
    """Router dependency: authenticates and rate-limits; returns the client id.

    Returns None when authentication is disabled (local development, self-hosting).
    """
    keys: dict[str, str] | None = request.app.state.api_keys
    if keys is None:
        return None
    if credentials is None:
        raise UnauthorizedError("Send an API key as 'Authorization: Bearer <key>'.")
    client_id = keys.get(digest(credentials.credentials))
    if client_id is None:
        raise UnauthorizedError("Unknown API key.")
    request.state.client_id = client_id  # read by the access log (ADR-0021)
    limiter: RateLimiter = request.app.state.rate_limiter
    retry_after = limiter.acquire(client_id)
    if retry_after is not None:
        raise RateLimitedError(client_id, retry_after)
    return client_id
