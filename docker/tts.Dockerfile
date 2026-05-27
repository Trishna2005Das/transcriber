# syntax=docker/dockerfile:1.7-labs
#
# TTS service — CPU-only Coqui VITS. No CUDA; cheaper to scale horizontally.

# ---------- stage: builder ---------------------------------------------------
FROM python:3.11-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential ca-certificates espeak-ng git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY app ./app

RUN python -m venv /opt/venv && \
    /opt/venv/bin/pip install --upgrade pip wheel && \
    /opt/venv/bin/pip install -e ".[tts]"

# ---------- stage: runtime ---------------------------------------------------
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    TTS_PORT=8001 \
    LOG_FORMAT=json

RUN apt-get update && apt-get install -y --no-install-recommends \
        espeak-ng ca-certificates curl libsndfile1 \
    && rm -rf /var/lib/apt/lists/*

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY pyproject.toml README.md ./
COPY app ./app

EXPOSE 8001
HEALTHCHECK --interval=15s --timeout=3s --start-period=120s --retries=5 \
    CMD curl -fsS http://127.0.0.1:${TTS_PORT:-8001}/health > /dev/null || exit 1

CMD ["sh", "-c", "uvicorn app.tts_server:app --host 0.0.0.0 --port ${TTS_PORT:-8001}"]
