"""Per-request context (request id, one access-log line, 500 problem for unhandled errors;
ADR-0021) and the request body size limit (ADR-0025).

The request id is accepted from or returned in the ``X-Request-ID`` header.
"""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from astroengine.api.problems import problem
from astroengine.metrics import Metrics, end_request, start_request
from astroengine.observability import request_id_var, trace_var

REQUEST_ID_HEADER = "X-Request-ID"
# Incoming ids are echoed into logs and headers: accept only a safe alphabet.
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
# W3C Trace Context, and Google's legacy header "TRACE_ID/SPAN_ID;o=1".
_TRACEPARENT = re.compile(r"^[0-9a-f]{2}-([0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$")
_CLOUD_TRACE = re.compile(r"^([0-9a-f]{32})(?:/\d+)?(?:;o=\d)?$")

access_log = logging.getLogger("astroengine.access")


def _logged_path(scope: Scope) -> str:
    """The URL path without the query string. No route has path parameters, so the path carries
    no personal data; a route that adds one must log its template instead (ADR-0021)."""
    return str(scope.get("path", ""))[:200]


class RequestContextMiddleware:
    """Assigns a request id, logs one line per request, turns unhandled errors into a 500 problem.

    Pure ASGI (not BaseHTTPMiddleware) so the context variable is visible to the endpoint and
    streaming is untouched.
    """

    def __init__(
        self,
        app: ASGIApp,
        gcp_project: str | None = None,
        metrics: Metrics | None = None,
    ) -> None:
        self.app = app
        self.gcp_project = gcp_project
        self.metrics = metrics or Metrics(None)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = _header(scope, b"x-request-id")
        request_id = (
            incoming if incoming and _VALID_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        )
        token = request_id_var.set(request_id)
        trace_token = trace_var.set(self._trace(scope))
        notes, notes_token = start_request()
        start = time.perf_counter()
        status = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status = message["status"]
                headers = list(message.get("headers", []))
                headers.append((REQUEST_ID_HEADER.lower().encode(), request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            access_log.exception("unhandled error")
            if response_started:
                raise
            response = problem(
                500, "internal-error", "Internal error", "An unexpected error occurred."
            )
            await response(scope, receive, send_wrapper)
        finally:
            elapsed = time.perf_counter() - start
            path = _logged_path(scope)
            # An operator-chosen label for the API key, set by api.auth; never the key itself.
            client = scope.get("state", {}).get("client_id")
            access_log.info(
                "%s %s %d",
                scope["method"],
                path,
                status,
                extra={
                    "fields": {
                        "method": scope["method"],
                        "path": path,
                        "status": status,
                        "duration_ms": round(elapsed * 1000, 2),
                        **({"client": client} if client else {}),
                        # Recognized by Cloud Logging; no URL query, no client IP (ADR-0021).
                        "httpRequest": {
                            "requestMethod": scope["method"],
                            "requestUrl": path,
                            "status": status,
                            "latency": f"{elapsed:.6f}s",
                        },
                    }
                },
            )
            self.metrics.record_request(
                method=scope["method"],
                route=self.metrics.route_of(path),
                status=status,
                client=client,
                seconds=elapsed,
                notes=notes,
            )
            end_request(notes_token)
            request_id_var.reset(token)
            trace_var.reset(trace_token)

    def _trace(self, scope: Scope) -> str | None:
        """Cloud Logging trace name from the platform's trace headers (ADR-0024)."""
        if not self.gcp_project:
            return None
        for header, pattern in (
            (b"traceparent", _TRACEPARENT),
            (b"x-cloud-trace-context", _CLOUD_TRACE),
        ):
            value = _header(scope, header)
            m = pattern.match(value.strip().lower()) if value else None
            if m:
                return f"projects/{self.gcp_project}/traces/{m.group(1)}"
        return None


class BodyTooLargeError(HTTPException):
    """A Starlette HTTPException so FastAPI's body parsing re-raises it instead of turning it into
    a 400; `api.problems` renders it as a 413 problem."""

    def __init__(self, limit: int) -> None:
        super().__init__(413, f"The request body exceeds {limit} bytes.")


def _too_large(limit: int) -> Response:
    return problem(413, "content-too-large", "Content too large", BodyTooLargeError(limit).detail)


class BodySizeLimitMiddleware:
    """Rejects request bodies over `max_bytes` before anything reads them (ADR-0025).

    Without it, FastAPI reads and JSON-decodes the whole body before the API-key dependency runs,
    so anyone could make an instance buffer tens of megabytes per request. A declared
    `Content-Length` over the limit is refused unread; otherwise the bytes are counted as they
    arrive (chunked uploads) and reading stops at the limit.
    """

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = _header(scope, b"content-length")
        if declared is not None and declared.strip().isdigit() and int(declared) > self.max_bytes:
            await _too_large(self.max_bytes)(scope, receive, send)
            return

        received = 0
        response_started = False

        async def counting_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise BodyTooLargeError(self.max_bytes)
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except BodyTooLargeError:
            if response_started:
                raise
            await _too_large(self.max_bytes)(scope, receive, send)


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return str(value.decode("latin-1"))
    return None
