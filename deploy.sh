#!/usr/bin/env bash
# One-shot deploy: create single .venv, install pyproject extras, fetch
# the Whisper model, then hand off to run.sh.
#
# Env knobs:
#   VENV_DIR      — virtualenv directory (default: .venv)
#   PYTHON        — python interpreter (default: python3)
#   CUDA_VERSION  — "cu121", "cu118", "cpu", or "" (skip torch override).
#                   When set, replaces the generic torch wheel with the
#                   matching one from pytorch.org.

set -euo pipefail

VENV_DIR="${VENV_DIR:-.venv}"
PYTHON="${PYTHON:-python3}"
CUDA_VERSION="${CUDA_VERSION:-cu121}"

echo "🚀 Deploying Transcriber"

if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "❌ $PYTHON not found on PATH" >&2
    exit 1
fi

if [ ! -d "$VENV_DIR" ]; then
    echo "📦 Creating venv at $VENV_DIR"
    "$PYTHON" -m venv "$VENV_DIR"
else
    echo "✅ Venv $VENV_DIR already exists"
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

echo "⬆️  Upgrading pip / wheel"
python -m pip install --upgrade pip wheel

echo "📥 Installing project (editable) with [asr,tts,agent,dev] extras"
pip install -e ".[asr,tts,agent,dev]"

if [ -n "$CUDA_VERSION" ] && [ "$CUDA_VERSION" != "skip" ]; then
    echo "🎯 Installing torch wheel for $CUDA_VERSION"
    pip install --force-reinstall --no-deps \
        "torch==2.5.1+$CUDA_VERSION" "torchaudio==2.5.1+$CUDA_VERSION" \
        --index-url "https://download.pytorch.org/whl/$CUDA_VERSION"
fi

if [ ! -d "whisper-hinglish-ct2" ]; then
    echo "🧠 Fetching Whisper model"
    python scripts/fetch_model.py || {
        echo "⚠️  Model fetch failed — set WHISPER_MODEL_HF_REPO or WHISPER_MODEL_URL"
        echo "    then re-run \`make download-model\` before \`./run.sh\`."
    }
fi

echo "🌟 Setup complete. Starting services…"
exec bash ./run.sh
