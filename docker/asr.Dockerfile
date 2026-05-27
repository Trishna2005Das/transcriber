# syntax=docker/dockerfile:1.7-labs
#
# ASR service — runs `app.streaming.server:app` on a CUDA-capable host.
# Model weights are NOT baked in; mount the `whisper-hinglish-ct2/` dir at
# /app/whisper-hinglish-ct2 or set WHISPER_MODEL_HF_REPO + run
# scripts/fetch_model.py at container start.

# ---------- stage: builder ---------------------------------------------------
FROM nvidia/cuda:12.3.0-cudnn9-runtime-ubuntu22.04 AS builder

ENV DEBIAN_FRONTEND=noninteractive \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.11 python3.11-venv python3.11-dev python3-pip \
        build-essential ca-certificates curl git \
    && rm -rf /var/lib/apt/lists/*

RUN ln -sf /usr/bin/python3.11 /usr/local/bin/python && \
    ln -sf /usr/bin/python3.11 /usr/local/bin/python3

WORKDIR /app
COPY pyproject.toml README.md ./
COPY app ./app
COPY scripts ./scripts

RUN python -m venv /opt/venv && \
    /opt/venv/bin/pip install --upgrade pip wheel && \
    /opt/venv/bin/pip install -e ".[asr]" && \
    /opt/venv/bin/pip install --force-reinstall --no-deps \
        torch==2.5.1+cu121 torchaudio==2.5.1+cu121 \
        --index-url https://download.pytorch.org/whl/cu121

# ---------- stage: runtime ---------------------------------------------------
FROM nvidia/cuda:12.3.0-cudnn9-runtime-ubuntu22.04 AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    ASR_PORT=8000 \
    ASR_DEVICE=cuda \
    LOG_FORMAT=json

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3.11 ca-certificates curl \
    && rm -rf /var/lib/apt/lists/* \
    && ln -sf /usr/bin/python3.11 /usr/local/bin/python \
    && ln -sf /usr/bin/python3.11 /usr/local/bin/python3

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY pyproject.toml README.md ./
COPY app ./app
COPY scripts ./scripts

EXPOSE 8000
# Healthcheck pings /metrics — it's the cheapest endpoint that proves the
# FastAPI worker is alive without exercising the model.
HEALTHCHECK --interval=15s --timeout=3s --start-period=60s --retries=5 \
    CMD curl -fsS http://127.0.0.1:${ASR_PORT:-8000}/metrics > /dev/null || exit 1

CMD ["sh", "-c", "uvicorn app.streaming.server:app --host 0.0.0.0 --port ${ASR_PORT:-8000}"]
