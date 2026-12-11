"""Structured logging with request-id correlation (ADR-0021).

Logs never carry request bodies or query strings: birth data is personal.
"""

from __future__ import annotations

import json
import logging
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Literal

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
# "projects/<id>/traces/<trace>" when running on Google Cloud (ADR-0024).
trace_var: ContextVar[str | None] = ContextVar("trace", default=None)
TRACE_FIELD = "logging.googleapis.com/trace"

LogFormat = Literal["json", "text"]


def current_request_id() -> str | None:
    return request_id_var.get()


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        record.trace = trace_var.get()
        return True


class JsonFormatter(logging.Formatter):
    """One JSON object per line. `severity` and `message` are the keys Cloud Logging reads."""

    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        if record.exc_info:
            # A stack trace inside `message` is what error-reporting tools detect.
            message += "\n" + "".join(traceback.format_exception(*record.exc_info))
        entry: dict[str, object] = {
            "severity": record.levelname,
            "message": message,
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "logger": record.name,
        }
        request_id = getattr(record, "request_id", None)
        if request_id:
            entry["request_id"] = request_id
        trace = getattr(record, "trace", None)
        if trace:
            # Groups this line with the platform's own request log entry.
            entry[TRACE_FIELD] = trace
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            entry.update(fields)
        return json.dumps(entry, ensure_ascii=False, default=str)


class TextFormatter(logging.Formatter):
    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s: %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        request_id = getattr(record, "request_id", None)
        if request_id:
            line += f" request_id={request_id}"
        fields = getattr(record, "fields", None)
        if isinstance(fields, dict):
            line += "".join(f" {k}={v}" for k, v in fields.items() if not isinstance(v, dict))
        return line


def configure_logging(fmt: LogFormat, level: str) -> None:
    """Route every log record (uvicorn's included) to one stdout handler. Idempotent.

    Uvicorn's own access log is silenced: the request middleware replaces it, with request ids.
    """
    root = logging.getLogger()
    for h in [h for h in root.handlers if getattr(h, "_astroengine", False)]:
        root.removeHandler(h)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if fmt == "json" else TextFormatter())
    handler.addFilter(_RequestIdFilter())
    handler._astroengine = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level.upper())
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
