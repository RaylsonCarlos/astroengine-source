"""Application metrics with OpenTelemetry (ADR-0045).

Attribute values come only from fixed sets: route templates, status codes, problem slugs, warning
codes and the operator's client labels. Nothing from a request's content is ever recorded.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Literal

from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import MetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
from opentelemetry.sdk.resources import Resource

from astroengine import __version__

MetricsMode = Literal["off", "otlp", "gcp"]

DURATION = "http.server.request.duration"
REQUESTS = "astroengine.requests"
PROBLEMS = "astroengine.problems"
WARNINGS = "astroengine.warnings"
# Seconds; the slowest accepted request takes about one second (ADR-0033).
DURATION_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
OTHER_ROUTE = "other"
ANONYMOUS = "anonymous"

TELEMETRY_ENDPOINT = "https://telemetry.googleapis.com/v1/metrics"
# The Telemetry API takes at most 200 data points per request.
TELEMETRY_BATCH = 200
_GCP_SCOPES = ("https://www.googleapis.com/auth/cloud-platform",)


@dataclass
class RequestNotes:
    """What the handlers report about the current request, recorded when it ends."""

    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


_notes: ContextVar[RequestNotes | None] = ContextVar("request_notes", default=None)


def note_problem(slug: str) -> None:
    notes = _notes.get()
    if notes is not None:
        notes.problems.append(slug)


def note_warning(code: str) -> None:
    notes = _notes.get()
    if notes is not None:
        notes.warnings.append(code)


def start_request() -> tuple[RequestNotes, object]:
    """Opens the notes of a request; pass the token to `end_request`."""
    notes = RequestNotes()
    return notes, _notes.set(notes)


def end_request(token: object) -> None:
    _notes.reset(token)  # type: ignore[arg-type]


def status_class(status: int) -> str:
    return f"{status // 100}xx"


class Metrics:
    """The service's instruments; every method is a no-op when metrics are off."""

    def __init__(self, provider: MeterProvider | None) -> None:
        self.provider = provider
        # Every path the application serves, set at startup; any other path is `other`.
        self.routes: frozenset[str] = frozenset()
        if provider is None:
            return
        meter = provider.get_meter("astroengine", __version__)
        self._duration = meter.create_histogram(
            DURATION, unit="s", description="Duration of HTTP requests"
        )
        self._requests = meter.create_counter(
            REQUESTS, unit="{request}", description="Requests by route, status class and client"
        )
        self._problems = meter.create_counter(
            PROBLEMS, unit="{problem}", description="Problem responses by type and route"
        )
        self._warnings = meter.create_counter(
            WARNINGS, unit="{warning}", description="Warnings returned, by code and route"
        )

    @property
    def enabled(self) -> bool:
        return self.provider is not None

    def route_of(self, path: str) -> str:
        return path if path in self.routes else OTHER_ROUTE

    def record_request(
        self,
        *,
        method: str,
        route: str,
        status: int,
        client: str | None,
        seconds: float,
        notes: RequestNotes,
    ) -> None:
        if self.provider is None:
            return
        self._duration.record(
            seconds,
            {
                "http.request.method": method,
                "http.route": route,
                "http.response.status_code": status,
            },
        )
        self._requests.add(
            1,
            {
                "http.route": route,
                "http.response.status_class": status_class(status),
                "astroengine.client": client or ANONYMOUS,
            },
        )
        for slug in notes.problems:
            self._problems.add(1, {"problem.type": slug, "http.route": route})
        for code in notes.warnings:
            self._warnings.add(1, {"warning.code": code, "http.route": route})

    def shutdown(self) -> None:
        """Exports what is pending and stops the exporter."""
        if self.provider is not None:
            self.provider.shutdown()


def build_metrics(
    mode: MetricsMode,
    *,
    gcp_project: str | None = None,
    readers: Sequence[MetricReader] | None = None,
) -> Metrics:
    """Instruments for `mode`. `readers` replaces the exporter (tests read metrics in memory)."""
    if readers is None and mode == "off":
        return Metrics(None)
    # Resource.create also reads OTEL_RESOURCE_ATTRIBUTES and OTEL_SERVICE_NAME.
    resource = Resource.create(
        {
            "service.name": "astroengine",
            "service.version": __version__,
            # Each process writes its own series; instances never overwrite each other's.
            "service.instance.id": uuid.uuid4().hex,
        }
    )
    if readers is None:
        readers = [PeriodicExportingMetricReader(_exporter(mode, gcp_project, resource))]
    if mode == "gcp":
        resource = resource.merge(Resource({"gcp.project_id": gcp_project or ""}))
    view = View(
        instrument_name=DURATION,
        aggregation=ExplicitBucketHistogramAggregation(DURATION_BUCKETS),
    )
    return Metrics(MeterProvider(metric_readers=readers, resource=resource, views=[view]))


def _exporter(mode: MetricsMode, gcp_project: str | None, resource: Resource) -> OTLPMetricExporter:
    if mode == "otlp":
        # Endpoint, headers and timeout from the standard OTEL_EXPORTER_OTLP_* variables.
        return OTLPMetricExporter()
    if not gcp_project:
        raise ValueError("ASTROENGINE_METRICS=gcp needs ASTROENGINE_GCP_PROJECT")
    attrs = resource.attributes
    if not any(k in attrs for k in ("location", "cloud.availability_zone", "cloud.region")):
        # The Telemetry API rejects points without a location.
        raise ValueError(
            "ASTROENGINE_METRICS=gcp needs a location, e.g. "
            "OTEL_RESOURCE_ATTRIBUTES=cloud.region=<region>"
        )
    import google.auth
    from google.auth.transport.requests import AuthorizedSession

    credentials, _ = google.auth.default(scopes=_GCP_SCOPES, quota_project_id=gcp_project)
    # AuthorizedSession refreshes the access token before it expires.
    return OTLPMetricExporter(
        endpoint=TELEMETRY_ENDPOINT,
        session=AuthorizedSession(credentials),  # type: ignore[no-untyped-call]
        max_export_batch_size=TELEMETRY_BATCH,
    )
