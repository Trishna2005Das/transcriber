# Transcriber API reference

Two services, no shared coupling other than the SQLite/Postgres
keystore. Both reject every request without a valid bearer token
unless `AUTH_DISABLED=true` is set on the host (dev mode only — every
request then emits an `auth_disabled_dev_only` warning log).

| Service | Default port | Default base URL |
|---|---|---|
| **ASR** (streaming) | 8000 | `http://<host>:8000` |
| **TTS** (synthesis) | 8001 | `http://<host>:8001` |

## Authentication

### How to get a key

```bash
docker compose -f docker/docker-compose.yml exec asr \
    python scripts/manage_keys.py issue --name "<integration-name>" --scopes asr,tts
```

The CLI prints the plaintext **once**. Format: `tx_<24-url-safe-chars>`.
The DB stores only the argon2id hash; lose it and you mint a new one.

### How to use it

| Channel | Header / mechanism |
|---|---|
| HTTP requests (TTS) | `Authorization: Bearer tx_...` |
| WebSocket (ASR) | `Sec-WebSocket-Protocol: bearer.tx_...` (preferred — no URL leakage), OR first text frame `{"type":"auth","token":"tx_..."}` within 5 s of `connect` |

Scopes are checked per endpoint:

- `/speak` requires `tts`
- `/ws/live` requires `asr`

A revoked or unknown key → HTTP 401 / WS close code 4401. Missing the
required scope → HTTP 403 / WS close code 4403.

## ASR — `/ws/live` (WebSocket)

### Audio format

| Property | Required |
|---|---|
| Codec | raw PCM, little-endian |
| Sample rate | 16 000 Hz |
| Channels | 1 (mono) |
| Sample type | float32 (preferred) or int16 |
| Chunk size | ≥ 1 frame; 100 ms (1600 samples float32 → 6400 bytes) recommended |

Frames are streamed as binary WebSocket messages. The server expects
contiguous audio — silence frames are fine, but gaps will be interpreted
as silence by the adaptive gate.

### Server-to-client messages

Every frame the server sends is a JSON text message with the same
schema:

```json
{
  "status": "ok",
  "buffer_seconds": 4.3,
  "committed": "main aaj office",
  "unstable": "nahi jaunga"
}
```

| Field | Meaning |
|---|---|
| `status` | `"ok"` for successful decodes, `"rate_limited"` if the inbound frame bucket is empty (server still alive — back off and resend) |
| `buffer_seconds` | how much audio is in the rolling buffer right now |
| `committed` | newly-committed words since the last `committed` non-empty (append these to your transcript) |
| `unstable` | best-guess preview of words not yet committed (overwrite the previous unstable, do NOT append) |

### Session lifecycle

1. Client opens WS with `bearer.<token>` subprotocol.
2. Server emits `ws_session_started` log + increments
   `asr_session_started_total{key_id="..."}`.
3. Server adapts its silence gate over the first ~500 ms (during which
   it never reports silence).
4. Client streams audio. Server emits one JSON frame per server tick
   (typically every 100 ms once the buffer ≥ 4 s).
5. Sustained silence (~1.5 s) finalises the current utterance —
   `committed` carries the remaining words and the buffer resets.
6. Client closes, OR server closes with one of:

| Close code | Reason | Action |
|---|---|---|
| 1000 | Normal closure | — |
| 4401 | Auth failure | Mint a fresh key (`docs/runbooks/key-rotation.md`) |
| 4403 | Missing scope | Re-issue the key with `--scopes asr` |
| 4408 | Session duration cap (`ASR_MAX_SESSION_SECONDS`, default 600 s) | Open a new session |
| 4429 | Concurrent-session cap per key (`ASR_MAX_CONCURRENT_PER_KEY`, default 3) | Close other sessions first |

### Rate limits

- Per-key inbound frame bucket: `ASR_FRAME_BURST` capacity (default 200),
  refill `ASR_FRAMES_PER_SEC` (default 20/s). Exceeding it gets you a
  `{"status": "rate_limited"}` frame but the connection stays open.

## TTS — `/speak` (HTTP)

### Request

```http
POST /speak HTTP/1.1
Authorization: Bearer tx_...
Content-Type: application/json

{
  "text": "Hello, how can I help you today?",
  "speaker": "p225"
}
```

- `text` — 1 to `TTS_MAX_TEXT_CHARS` chars (default 2000). Control
  chars (other than `\n`, `\r`, `\t`) are rejected with 400.
- `speaker` — optional, defaults to `p225` (Coqui VCTK speaker id).

### Response (200)

`Content-Type: audio/wav` — raw WAV bytes (PCM 16-bit, the model's
output sample rate, mono).

### Errors

| Status | Meaning |
|---|---|
| 400 | Text contains control characters |
| 401 | Missing or invalid bearer token |
| 403 | Token is valid but lacks the `tts` scope |
| 422 | Pydantic validation (text too long / empty) |
| 429 | Per-key rate limit (Retry-After: 1) |
| 500 | TTS synthesis crashed — see `tts_synthesis_failed` log |

### Rate limit

Per-key token bucket: `TTS_RATE_BURST` capacity (default 5), refill
`TTS_RATE_PER_SEC` per second (default 1.0).

## Common to both services

### `GET /metrics`

Prometheus exposition format. No auth — scrape from inside the private
network or behind a reverse proxy. Metric names are listed in
[grafana/README.md](grafana/README.md).

### `GET /health` (TTS only)

```json
{"status": "ok", "model": "tts_models/en/vctk/vits"}
```

No auth. Returns immediately; does NOT exercise the model. Used by the
Docker `HEALTHCHECK` in `docker/tts.Dockerfile`.

## Examples

See [`examples/`](examples/):

- `examples/curl.sh` — minimal shell session: mint a key, hit `/speak`,
  save WAV.
- `examples/python_client.py` — async client that streams a WAV file
  through `/ws/live` and prints the live transcript.

## Backward compatibility

This is API **v0**. Any incompatible change between v0 and v1 will be
announced with a 30-day deprecation window. URLs may gain a `/v1`
prefix once the schema stabilises.
