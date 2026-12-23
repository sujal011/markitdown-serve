FROM python:3.15-slim-trixie

ARG INSTALL_FULL_EXTRAS=true

ENV DEBIAN_FRONTEND=noninteractive \
    EXIFTOOL_PATH=/usr/bin/exiftool \
    FFMPEG_PATH=/usr/bin/ffmpeg \
    ORT_DISABLE_TELEMETRY=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    PORT=8083

RUN apt-get update \
    && if [ "$INSTALL_FULL_EXTRAS" = "true" ]; then \
        apt-get install -y --no-install-recommends ffmpeg libimage-exiftool-perl; \
    else \
        apt-get install -y --no-install-recommends libimage-exiftool-perl; \
    fi \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

WORKDIR /app

# Install dependencies first for fast layer caching on code changes
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$INSTALL_FULL_EXTRAS" = "true" ]; then \
        uv sync --frozen --no-dev --extra full --no-install-project; \
    else \
        uv sync --frozen --no-dev --no-install-project; \
    fi

COPY markitdown_serve ./markitdown_serve
COPY README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$INSTALL_FULL_EXTRAS" = "true" ]; then \
        uv sync --frozen --no-dev --extra full; \
    else \
        uv sync --frozen --no-dev; \
    fi

ENV PATH="/app/.venv/bin:$PATH"

RUN groupadd --system --gid 1000 appuser \
    && useradd --system --uid 1000 --gid appuser --home-dir /tmp appuser \
    && chown -R appuser:appuser /app

USER appuser
EXPOSE 8083

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8083\")}/health', timeout=4).read()" || exit 1

CMD ["sh", "-c", "exec uvicorn markitdown_serve.app:app --host 0.0.0.0 --port \"${PORT:-8083}\" --proxy-headers --forwarded-allow-ips='*'"]
