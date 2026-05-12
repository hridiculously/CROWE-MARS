# MARS — Phase 1 image (no local NLP models).
# Phase 2 adds a model-baking stage; for now we keep the image small.
# Final image size target: ~600 MB.

FROM python:3.11-slim-bookworm AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        pkg-config \
        libicu-dev \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libpangocairo-1.0-0 \
        && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY mars ./mars
RUN pip install --upgrade pip && pip install --user "."

# -------------------- runtime --------------------
FROM python:3.11-slim-bookworm AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/root/.local/bin:$PATH \
    MARS_LOG_JSON=true

RUN apt-get update && apt-get install -y --no-install-recommends \
        libicu72 \
        libpango-1.0-0 \
        libpangoft2-1.0-0 \
        libpangocairo-1.0-0 \
        && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY --from=builder /root/.local /root/.local
COPY mars ./mars
COPY data ./data
COPY alembic.ini ./
COPY alembic ./alembic
COPY config.example.yaml ./config.example.yaml

# A non-root user — compliance customers will rightly insist.
RUN groupadd -r mars && useradd -r -g mars -d /app -s /usr/sbin/nologin mars \
    && chown -R mars:mars /app
USER mars

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request,sys; \
        sys.exit(0 if urllib.request.urlopen('http://localhost:8000/health',timeout=3).status==200 else 1)"

ENTRYPOINT ["mars"]
CMD ["serve", "--host", "0.0.0.0", "--port", "8000"]
