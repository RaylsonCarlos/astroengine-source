"""Typed domain errors; ``api/`` maps them to RFC 7807 problems."""

from __future__ import annotations


class DomainError(Exception):
    """Base class for request-dependent failures of domain calculations."""


class RangeTooLargeError(DomainError):
    """A search or range exceeds its bound (ADR-0033); checked before calculating."""
