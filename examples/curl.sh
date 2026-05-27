#!/usr/bin/env bash
# Minimal end-to-end curl session against a running stack.
#
# Run from repo root after bringing the stack up:
#   docker compose -f docker/docker-compose.yml up -d
#   examples/curl.sh
#
# Override the defaults via env:
#   TTS_BASE_URL=http://my-host:8001 TRANSCRIBER_API_KEY=tx_... examples/curl.sh

set -euo pipefail

TTS_BASE_URL="${TTS_BASE_URL:-http://127.0.0.1:8001}"
ASR_BASE_URL="${ASR_BASE_URL:-http://127.0.0.1:8000}"

# --- 1. Mint a key if one isn't supplied -------------------------------------
if [ -z "${TRANSCRIBER_API_KEY:-}" ]; then
    echo ">>> No TRANSCRIBER_API_KEY set; minting one inside the asr container."
    OUTPUT="$(docker compose -f docker/docker-compose.yml exec -T asr \
        python scripts/manage_keys.py issue --name "curl-example" --scopes asr,tts)"
    echo "$OUTPUT"
    TRANSCRIBER_API_KEY="$(echo "$OUTPUT" | grep -oE 'tx_[A-Za-z0-9_-]+')"
    if [ -z "$TRANSCRIBER_API_KEY" ]; then
        echo "Failed to parse plaintext key from manage_keys output." >&2
        exit 1
    fi
    echo ">>> Using newly-minted key: ${TRANSCRIBER_API_KEY:0:11}…"
fi

# --- 2. /health (TTS only) ---------------------------------------------------
echo ">>> GET ${TTS_BASE_URL}/health"
curl -fsS "${TTS_BASE_URL}/health" | tee /dev/stderr
echo

# --- 3. /speak ---------------------------------------------------------------
echo ">>> POST ${TTS_BASE_URL}/speak"
curl -fsS -X POST \
    -H "Authorization: Bearer ${TRANSCRIBER_API_KEY}" \
    -H "Content-Type: application/json" \
    -d '{"text": "Hello from the example script."}' \
    "${TTS_BASE_URL}/speak" \
    -o /tmp/transcriber-example.wav

echo ">>> Wrote /tmp/transcriber-example.wav ($(wc -c < /tmp/transcriber-example.wav) bytes)"
file /tmp/transcriber-example.wav

# --- 4. /metrics -------------------------------------------------------------
echo ">>> GET ${TTS_BASE_URL}/metrics (first 20 lines)"
curl -fsS "${TTS_BASE_URL}/metrics" | head -20

# --- 5. Show what we'd send to the ASR WebSocket (informational only) --------
cat <<EOF

>>> ASR WebSocket connection (informational):
    wscat does not support custom subprotocols cleanly; use
    examples/python_client.py instead for a working streaming demo.

    Manual handshake header:
      Sec-WebSocket-Protocol: bearer.${TRANSCRIBER_API_KEY:0:11}…

    URL:
      ${ASR_BASE_URL//http:/ws:}/ws/live
EOF
