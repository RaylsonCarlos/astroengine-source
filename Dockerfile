# syntax=docker/dockerfile:1
# Python 3.12 everywhere (ADR-0011). pyswisseph has no prebuilt 3.12 wheel: the builder compiles it.
# Images pinned by digest (multi-platform index) in literal FROM lines, so Dependabot can propose
# updates (ADR-0027). Keep both python stages on the same digest.
FROM ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 AS uv

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS builder
RUN apt-get update && apt-get install -y --no-install-recommends gcc g++ libc6-dev \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-editable --no-install-project
COPY README.md LICENSE NOTICE ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

COPY scripts ./scripts
RUN .venv/bin/python scripts/fetch_ephemeris.py /app/data/ephe
# GeoNames is republished daily (not pinnable): provenance is recorded inside the DB (ADR-0014).
RUN .venv/bin/python scripts/build_geodb.py /app/data/geo/geonames.sqlite

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS runtime
RUN useradd --system --uid 10001 astro
WORKDIR /app
COPY --from=builder /app/.venv /app/.venv
COPY --from=builder /app/data /app/data
COPY LICENSE NOTICE ./
ENV PATH="/app/.venv/bin:$PATH" \
    ASTROENGINE_EPHE_PATH=/app/data/ephe \
    ASTROENGINE_GEODB_PATH=/app/data/geo/geonames.sqlite \
    ASTROENGINE_LOG_FORMAT=json \
    ASTROENGINE_AUTH=required \
    PYTHONUNBUFFERED=1
# Auth is required: the container refuses to start until ASTROENGINE_API_KEYS is set (ADR-0023).
USER astro
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "astroengine.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
