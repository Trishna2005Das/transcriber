#!/usr/bin/env bash
# Start ASR (:8000) + TTS (:8001) + agent. Single-venv layout.
#
# Env knobs:
#   VENV_DIR       — virtualenv directory (default: .venv, falls back to env / venv)
#   ASR_PORT       — default 8000
#   TTS_PORT       — default 8001
#   STARTUP_TIMEOUT — seconds to wait for each port (default: 60)

set -euo pipefail

ASR_PORT="${ASR_PORT:-8000}"
TTS_PORT="${TTS_PORT:-8001}"
STARTUP_TIMEOUT="${STARTUP_TIMEOUT:-60}"

# Resolve venv: prefer $VENV_DIR, then .venv, then legacy env / venv.
if [ -n "${VENV_DIR:-}" ] && [ -d "$VENV_DIR" ]; then
    VENV="$VENV_DIR"
elif [ -d ".venv" ]; then
    VENV=".venv"
elif [ -d "env" ]; then
    VENV="env"
elif [ -d "venv" ]; then
    VENV="venv"
else
    echo "❌ No virtualenv found. Run \`make install\` first." >&2
    exit 1
fi

# Activate (POSIX or Git-Bash-on-Windows).
if [ -f "$VENV/bin/activate" ]; then
    # shellcheck disable=SC1091
    source "$VENV/bin/activate"
elif [ -f "$VENV/Scripts/activate" ]; then
    # shellcheck disable=SC1091
    source "$VENV/Scripts/activate"
else
    echo "❌ Cannot activate $VENV — missing bin/activate or Scripts/activate." >&2
    exit 1
fi

# --- Port readiness probe -----------------------------------------------------
wait_for_port() {
    local port="$1"
    local timeout="${2:-$STARTUP_TIMEOUT}"
    local label="${3:-:$port}"
    for ((i = 1; i <= timeout; i++)); do
        if (echo > "/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
            echo "✅ $label is up (after ${i}s)"
            return 0
        fi
        sleep 1
    done
    echo "❌ Timed out after ${timeout}s waiting for $label" >&2
    return 1
}

ASR_PID=""
TTS_PID=""

cleanup() {
    local exit_code=$?
    echo
    echo "🛑 Shutting down…"
    for pid in "$ASR_PID" "$TTS_PID"; do
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill -TERM "$pid" 2>/dev/null || true
        fi
    done
    # Give them 5s to exit gracefully, then SIGKILL.
    sleep 5 &
    local wait_pid=$!
    while kill -0 "$wait_pid" 2>/dev/null; do
        local any_alive=0
        for pid in "$ASR_PID" "$TTS_PID"; do
            if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
                any_alive=1
            fi
        done
        [ "$any_alive" = "0" ] && { kill "$wait_pid" 2>/dev/null || true; break; }
        sleep 0.5
    done
    for pid in "$ASR_PID" "$TTS_PID"; do
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill -KILL "$pid" 2>/dev/null || true
        fi
    done
    exit "$exit_code"
}
trap cleanup EXIT INT TERM

# --- Launch services ----------------------------------------------------------
echo "🚀 Starting ASR server on :$ASR_PORT…"
python -m uvicorn app.streaming.server:app --host 0.0.0.0 --port "$ASR_PORT" &
ASR_PID=$!

echo "🚀 Starting TTS server on :$TTS_PORT…"
python -m uvicorn app.tts_server:app --host 0.0.0.0 --port "$TTS_PORT" &
TTS_PID=$!

wait_for_port "$ASR_PORT" "$STARTUP_TIMEOUT" "ASR :$ASR_PORT" || exit 1
wait_for_port "$TTS_PORT" "$STARTUP_TIMEOUT" "TTS :$TTS_PORT" || exit 1

echo "🎙️ Starting Voice AI Sales Agent…"
python run_agent.py
