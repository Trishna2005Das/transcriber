# Hinglish Transcriber — `demo` Branch Runbook

**Goal:** a single clickable URL on your resume that shows live Hinglish transcription, hosted ₹0/month, no cold-start surprises, no credit card.

**Strategy:** the `develop` branch keeps its production ambitions intact. This runbook builds a parallel `demo` branch that strips the agent loop, replaces self-hosted Whisper with a Groq API proxy, bundles a frontend into the backend repo, and ships to Vercel as one deployment. The two branches never merge.

This document is for Claude Code. `[CC]` = Claude Code executes. `[YOU]` = a decision or action only you can do. `[OPS]` = account creation, DNS, secrets.

---

## 0. The architecture you're building (read first, then execute)

```
┌──────────────────────────────────────────────────────────┐
│  Browser (any visitor)                                   │
│  ─ React frontend served as static files from Vercel     │
│  ─ Captures mic audio via Web Audio API                  │
│  ─ Streams PCM chunks over WebSocket                     │
└────────────┬─────────────────────────────────────────────┘
             │  wss://transcriber-demo.vercel.app/api/ws
             ▼
┌──────────────────────────────────────────────────────────┐
│  Vercel Serverless Function (Python FastAPI via Mangum)  │
│  ─ Receives audio chunks, buffers ~2-3s segments         │
│  ─ Forwards each segment to Groq Whisper API             │
│  ─ Returns text to client over WebSocket                 │
│  ─ No model loaded locally. Cold start ~1-2s.            │
└────────────┬─────────────────────────────────────────────┘
             │  HTTPS POST (audio file)
             ▼
┌──────────────────────────────────────────────────────────┐
│  Groq Cloud API (free tier)                              │
│  ─ whisper-large-v3-turbo                                │
│  ─ 228× real-time, ~150ms for 5s of audio                │
│  ─ 2000 requests/day free, no credit card                │
└──────────────────────────────────────────────────────────┘
```

**Why this and not self-hosting Whisper on Render free:**

| Option | Cold start | Latency | Uptime | RAM headroom | Verdict |
|---|---|---|---|---|---|
| Render free + faster-whisper tiny | 30-60s | 5-10s/chunk | Sleeps in 15min | 512MB (tight) | Painful demo |
| HF Spaces free CPU + tiny | None (always on) | 8-15s/chunk | 30min idle then sleeps | 16GB | Slow but stable |
| **Vercel + Groq proxy** | **1-2s** | **150-300ms/chunk** | **Always cold-start-cheap** | **N/A** | **Recommended** |
| Render free + Groq proxy | 30-60s first hit | Then 150-300ms | Sleeps in 15min | Plenty | Acceptable backup |

The Groq path wins because the heavy compute is on Groq's hardware, not yours. Your proxy is a thin Python file that has no model to load, no GPU to wait for, and a cold start measured in seconds, not minutes.

**Risk to name out loud:** Groq free tier is 2000 Whisper requests/day. If your demo goes viral (a recruiter posts it, 500 people click), you'll hit the cap. Mitigations in §6.

---

## Phase A — Carve the branch (30 minutes)

### A.1 Create the branch from main, not develop `[CC]`
```bash
git checkout main
git pull
git checkout -b demo
git push -u origin demo
```

Why `main` and not `develop` (the artist formerly known as `text-to-voice-reply`)? `develop` carries Gemini, TTS, custom Whisper weights, two venvs, a SQLite database, and an agent loop. None of that ships to the demo. Starting from `main` gives you a clean Phase-1 ASR foundation to strip down, not a Phase-3 agent stack to gut.

### A.2 Document the branch's purpose in the repo `[CC]`
Create `BRANCH_PURPOSE.md` at repo root on the `demo` branch only:

```markdown
# `demo` branch

This branch is intentionally a different product from `develop`.

- **Audience:** recruiters clicking a resume link
- **Constraint:** ₹0/month, no credit card, no GPU, no model weights
- **Architecture:** Vercel-hosted Python proxy + React frontend; Groq Whisper API for inference
- **Non-goals:** Hinglish-tuned model, TTS, agent loop, multi-tenancy, persistence
- **DO NOT merge `develop` into this branch. DO NOT merge this into `develop`.**
- **DO NOT cherry-pick the agent loop, gemini_brain, tts_server, or whisper-hinglish-ct2 references.**

If `develop` ships features that the demo should adopt (e.g., a UI improvement), port them by hand, not by merge.
```

This file is load-bearing. It exists so that you in 3 months don't accidentally merge and discover Render is trying to load 1.5GB of model weights.

### A.3 Strip everything not needed for the demo `[CC]`
On the `demo` branch, delete:
- `app/asr/model.py` references to local Whisper (replace with Groq client, §B.2)
- `app/asr/fuzzy_normalizer.py` — Hinglish vocab corrections; the demo can run without these for v1, add back in Phase D if needed
- `app/asr/bias.py` — was a stub anyway
- `app/asr/romanizer.py` — keep if you want Devanagari → Roman post-processing in the demo, drop otherwise
- `app/asr/stitcher.py` — keep only if you use the chunked-transcribe flow (we won't initially)
- `app/streaming/engine.py` — unused, gone
- `whisper-hinglish-ct2/` references everywhere — `.gitignore` it
- Anything related to: `gemini_brain`, `tts_server`, `tts_service`, `run_agent`, `mic_client`, `test_mic`, the `env_tts` venv, `requirements_tts.txt`, `app/db.py`, `sessions.db`
- `run.sh`, `run.ps1`, `deploy.sh`, `deploy.ps1` — Vercel does deploy, you don't need shell scripts

What stays:
- FastAPI app skeleton (`app/main.py`)
- Audio buffer logic (`app/streaming/buffer.py`) — useful for accumulating chunks before sending to Groq
- The WebSocket route (will be rewritten)

Commit message: `chore(demo): strip agent loop, local model, and production-only modules`.

---

## Phase B — Build the backend proxy (2-3 hours)

### B.1 New repo layout `[CC]`
```
transcriber/                       # repo root, demo branch
├── api/
│   └── index.py                   # Vercel serverless entrypoint (FastAPI app)
├── app/
│   ├── __init__.py
│   ├── groq_client.py             # thin wrapper around Groq Whisper API
│   ├── websocket_handler.py       # streaming logic
│   └── audio_buffer.py            # ported from streaming/buffer.py, simplified
├── frontend/
│   ├── index.html
│   ├── app.js
│   └── style.css
├── public/                        # built frontend output (Vercel serves from here)
├── requirements.txt               # 5-6 lines, pinned
├── vercel.json                    # Vercel routing config
├── .gitignore
├── .env.example
├── BRANCH_PURPOSE.md
└── README.md
```

Vercel convention: anything under `api/` becomes a serverless function. Anything under `public/` is served as a static file. The frontend lives under `frontend/` for development, and a build step (or just `cp`) puts it into `public/`.

### B.2 Groq client `[CC]`
Create `app/groq_client.py`:

```python
"""Thin async wrapper around Groq's Whisper transcription endpoint.

Why async: we want to fire transcription concurrently with the next audio
chunk arriving, so the WebSocket loop doesn't block on HTTP I/O.

Why httpx and not the groq SDK: SDK pulls heavy deps (anyio, pydantic v2
extras) that bloat Vercel cold-start. httpx is already present transitively
and we use ~20 lines of it.
"""

import io
import os
import logging
import httpx

logger = logging.getLogger(__name__)

GROQ_API_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
GROQ_MODEL = "whisper-large-v3-turbo"  # 216× real-time, multilingual, $0.04/hr paid

# Single shared client for connection pooling across requests within one
# warm Lambda. Created lazily so module import stays cheap.
_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None:
        _client = httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0))
    return _client


async def transcribe(
    audio_bytes: bytes,
    language: str | None = None,
    prompt: str | None = None,
) -> dict:
    """Send a WAV/MP3/M4A bytes payload to Groq Whisper.

    Args:
        audio_bytes: encoded audio (Groq accepts WAV, MP3, M4A, FLAC, OGG, WebM).
                     PCM frames must be wrapped in a WAV container before calling.
        language: ISO-639-1 hint. None lets Whisper auto-detect.
                  For Hinglish, leaving this None tends to do better than
                  forcing 'hi' or 'en' — code-switching breaks single-language
                  decoders.
        prompt: domain vocabulary hint (e.g., names, jargon). Max ~224 tokens.

    Returns:
        {"text": "...", "language": "...", "duration": ...}

    Raises:
        httpx.HTTPStatusError on 4xx/5xx. Caller decides retry policy.
    """
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("GROQ_API_KEY environment variable not set")

    files = {"file": ("audio.wav", io.BytesIO(audio_bytes), "audio/wav")}
    data = {
        "model": GROQ_MODEL,
        "response_format": "json",
        "temperature": "0",  # deterministic; less hallucination on silence
    }
    if language:
        data["language"] = language
    if prompt:
        data["prompt"] = prompt

    headers = {"Authorization": f"Bearer {api_key}"}

    client = _get_client()
    response = await client.post(
        GROQ_API_URL,
        files=files,
        data=data,
        headers=headers,
    )
    response.raise_for_status()
    return response.json()
```

A few decisions in this file worth understanding:

- **`temperature=0` is deliberate.** Whisper's well-known hallucination on silence ("Thanks for watching!", "Subscribe to my channel") gets *worse* with non-zero temperature. For a demo where silence is common, lock it down.
- **Lazy client creation.** Vercel Python functions cold-start fast (~1s) but only if module import is cheap. Creating `httpx.AsyncClient()` at import time costs nothing measurable, but the pattern matters when you add more clients later.
- **Don't force language.** Hinglish is code-switching by definition. Passing `language="hi"` makes Whisper transliterate English words into Devanagari; passing `language="en"` makes it drop Hindi entirely. Let it auto-detect and live with the trade-off.
- **No retries here.** The caller (websocket handler) decides retry policy because it knows about UX trade-offs (a delayed retry is worse than a dropped chunk for live demo).

### B.3 Audio buffer (PCM → WAV) `[CC]`
Create `app/audio_buffer.py`. The browser sends raw PCM Float32 over WebSocket; Groq expects a container format. You need to accumulate ~2-3 seconds of PCM, wrap in a WAV header, and ship.

```python
"""Accumulate PCM frames from a WebSocket, emit WAV-encoded segments.

The browser's AudioContext gives us Float32 samples at the device sample rate
(usually 48000 Hz). We downsample to 16000 Hz (Whisper's native rate) on
the client side to save bandwidth, then send Float32 PCM over the wire.

This buffer holds N seconds of audio, then encodes it as a WAV blob on demand.
"""

import io
import struct
import wave
import numpy as np


SAMPLE_RATE = 16000
SEGMENT_SECONDS = 3.0          # send to Groq every 3 seconds of audio
SEGMENT_SAMPLES = int(SAMPLE_RATE * SEGMENT_SECONDS)


class PcmBuffer:
    """Sliding buffer of Float32 PCM samples. Not thread-safe; one per session."""

    def __init__(self) -> None:
        self._samples: list[np.ndarray] = []
        self._total_samples = 0

    def add(self, pcm_float32: bytes) -> None:
        """Append a chunk of PCM Float32 bytes."""
        arr = np.frombuffer(pcm_float32, dtype=np.float32)
        self._samples.append(arr)
        self._total_samples += len(arr)

    def has_segment(self) -> bool:
        return self._total_samples >= SEGMENT_SAMPLES

    def pop_segment_wav(self) -> bytes:
        """Pop oldest SEGMENT_SAMPLES samples and return as WAV bytes."""
        if not self.has_segment():
            raise ValueError("not enough samples buffered")

        # Concatenate, take the segment, leave the remainder for next time.
        merged = np.concatenate(self._samples)
        segment = merged[:SEGMENT_SAMPLES]
        remainder = merged[SEGMENT_SAMPLES:]

        # Reset internal state with just the remainder.
        self._samples = [remainder] if len(remainder) > 0 else []
        self._total_samples = len(remainder)

        # Float32 in [-1.0, 1.0] → int16 PCM for the WAV container.
        int16 = np.clip(segment * 32767.0, -32768, 32767).astype(np.int16)

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)              # 16-bit
            wav.setframerate(SAMPLE_RATE)
            wav.writeframes(int16.tobytes())
        return buf.getvalue()

    def drain_wav(self) -> bytes | None:
        """Return whatever's in the buffer as WAV, or None if empty.

        Called at session end to flush the tail.
        """
        if self._total_samples == 0:
            return None
        merged = np.concatenate(self._samples)
        self._samples = []
        self._total_samples = 0
        int16 = np.clip(merged * 32767.0, -32768, 32767).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(SAMPLE_RATE)
            wav.writeframes(int16.tobytes())
        return buf.getvalue()
```

A few notes on choices:

- **3-second segments, not 1-second.** Groq's per-request overhead (~100-200ms HTTP RTT + queue time) means 1-second segments give you 30% overhead per chunk. 3 seconds amortizes the overhead while still feeling "live" — perceived as "I spoke, then it appeared a beat later," which is fine for a demo. If you want sub-second perceived latency you'd need a streaming WS API to Groq, which Groq doesn't currently offer for Whisper (only for chat).
- **Float32 over the wire, not int16.** Saves you a client-side conversion that drops precision before VAD or normalization. Bandwidth at 16kHz × 4 bytes = 64 KB/s; trivial for any modern connection.
- **No VAD here.** Whisper's own VAD (via `temperature=0` + the model's silence priors) is good enough for a demo. Adding Silero VAD or energy-based gating is the right move for production but adds 30MB of dependencies — kills your Vercel cold start.

### B.4 WebSocket handler `[CC]`
Create `app/websocket_handler.py`:

```python
"""WebSocket handler for /api/ws.

Protocol (client → server):
    Binary frames: raw Float32 PCM @ 16kHz mono
    Text frames:   JSON control messages, e.g. {"type": "end"}

Protocol (server → client):
    Text frames only: JSON, e.g.
    {"type": "partial", "text": "hello kya"}
    {"type": "final", "text": "hello kya haal hai"}
    {"type": "error", "message": "..."}
"""

import asyncio
import json
import logging

from fastapi import WebSocket, WebSocketDisconnect
import httpx

from app.audio_buffer import PcmBuffer
from app.groq_client import transcribe

logger = logging.getLogger(__name__)

# Hard caps to keep the demo from being abused.
MAX_SESSION_SECONDS = 60       # one minute per connection
MAX_CONCURRENT_GROQ_CALLS = 1  # per session; serialize to avoid out-of-order


async def handle_websocket(ws: WebSocket) -> None:
    await ws.accept()
    buffer = PcmBuffer()
    transcript_so_far = ""
    session_start = asyncio.get_event_loop().time()

    # Serialize Groq calls within a session so transcripts arrive in order.
    transcribe_lock = asyncio.Lock()

    async def transcribe_and_send(wav_bytes: bytes, is_final: bool) -> None:
        async with transcribe_lock:
            try:
                result = await transcribe(wav_bytes)
                text = result.get("text", "").strip()
                if not text:
                    return
                nonlocal transcript_so_far
                transcript_so_far = (
                    f"{transcript_so_far} {text}".strip()
                    if transcript_so_far else text
                )
                await ws.send_text(json.dumps({
                    "type": "final" if is_final else "partial",
                    "text": text,
                    "transcript": transcript_so_far,
                }))
            except httpx.HTTPStatusError as e:
                logger.warning("groq_http_error", extra={
                    "status": e.response.status_code,
                    "body": e.response.text[:200],
                })
                if e.response.status_code == 429:
                    await ws.send_text(json.dumps({
                        "type": "error",
                        "message": "Demo daily quota reached. Please try again tomorrow.",
                    }))
                else:
                    await ws.send_text(json.dumps({
                        "type": "error",
                        "message": "Transcription service unavailable.",
                    }))
            except Exception:
                logger.exception("transcribe_failed")

    try:
        while True:
            # Enforce session cap.
            if asyncio.get_event_loop().time() - session_start > MAX_SESSION_SECONDS:
                await ws.send_text(json.dumps({
                    "type": "error",
                    "message": "Session limit reached (60s). Refresh to start a new one.",
                }))
                break

            message = await ws.receive()

            if message["type"] == "websocket.disconnect":
                break

            if "bytes" in message and message["bytes"] is not None:
                buffer.add(message["bytes"])
                if buffer.has_segment():
                    wav = buffer.pop_segment_wav()
                    # Fire and forget; lock serializes ordering.
                    asyncio.create_task(transcribe_and_send(wav, is_final=False))

            elif "text" in message and message["text"] is not None:
                try:
                    msg = json.loads(message["text"])
                except json.JSONDecodeError:
                    continue
                if msg.get("type") == "end":
                    tail = buffer.drain_wav()
                    if tail:
                        await transcribe_and_send(tail, is_final=True)
                    break

    except WebSocketDisconnect:
        pass
    finally:
        # Make sure any in-flight task gets a chance to send before close.
        await asyncio.sleep(0.1)
        try:
            await ws.close()
        except Exception:
            pass
```

A few choices to internalize:

- **Lock-serialized Groq calls.** If you fire 3 segments in parallel and they return out of order, your transcript jumbles. The lock costs you concurrency you don't have anyway (Groq's queue is the bottleneck, not your asyncio loop).
- **`asyncio.create_task` + lock pattern.** Lets the WebSocket keep receiving audio while a transcription is in flight. Without this, you'd drop frames during the ~150-300ms Groq RTT.
- **60-second session cap.** Generous for a demo, prevents a single visitor from burning your 2000 daily Groq calls. (60s of audio = 20 calls at 3s segments.)
- **429 handling exposed to user.** Don't silently fail. A recruiter who sees "Demo daily quota reached" thinks "popular project"; one who sees a hung mic thinks "broken project."

### B.5 Vercel entrypoint `[CC]`
Create `api/index.py`:

```python
"""Vercel serverless entrypoint.

Vercel's Python runtime expects a top-level `app` (ASGI) or `handler`
(WSGI) variable in any file under /api. FastAPI is ASGI, so we just
export `app`.
"""

import logging
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware

from app.websocket_handler import handle_websocket

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="Hinglish Transcriber Demo")

# The frontend is served from the same Vercel domain, so CORS in theory
# isn't needed — but explicit is cheap.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


@app.websocket("/api/ws")
async def ws_route(websocket: WebSocket) -> None:
    await handle_websocket(websocket)
```

### B.6 Dependencies `[CC]`
Create `requirements.txt`. Pin everything; unpinned Vercel deploys break six months later when a transitive dep makes a breaking change.

```
fastapi==0.115.0
httpx==0.27.2
numpy==2.1.1
uvicorn==0.30.6
```

That's it. No torch, no librosa, no faster-whisper, no transformers. Vercel cold start should be 1-2 seconds, well under their 10s limit. **If you find yourself adding a heavy dep here, stop and ask whether the demo actually needs it.**

### B.7 Vercel routing config `[CC]`
Create `vercel.json`:

```json
{
  "version": 2,
  "builds": [
    { "src": "api/index.py", "use": "@vercel/python" },
    { "src": "public/**", "use": "@vercel/static" }
  ],
  "routes": [
    { "src": "/api/(.*)", "dest": "/api/index.py" },
    { "src": "/(.*)", "dest": "/public/$1" }
  ]
}
```

⚠️ **Vercel WebSocket caveat — read carefully.** Vercel's Python serverless runtime historically did not support WebSockets, and as of early 2026 this is **still the case for the standard Python runtime**. WebSockets work on Vercel's Edge runtime and Node.js runtime, but not on Python serverless functions.

You have two paths:

- **Path 1 (recommended): switch the proxy to Node.js.** Rewrite `api/index.py` as `api/ws.js` using `ws` + the Groq REST API in Node. Same logic, ~100 lines of JS. Vercel WebSockets on Node work out of the box.
- **Path 2: deploy the Python backend on Render free** and keep only the frontend on Vercel. The frontend calls back to the Render URL for WebSocket. You give up the "single deploy" cleanness but keep the Python.

For a college project resume demo, **Path 1 is the right answer** — fewer moving parts, single URL, single deploy, single repo. I'll write both runbook sections; pick at execution time.

### B.7-alt — Node.js variant of the backend (Path 1) `[CC]`

If you pick Path 1, replace `api/index.py` with `api/ws.js`. Same protocol, same Groq client, no Python:

```javascript
// api/ws.js — Vercel Edge or Node runtime with WebSocket support.
//
// Receives Float32 PCM @ 16kHz mono from the client over WebSocket,
// accumulates 3-second segments, encodes as WAV, sends to Groq Whisper API.

import { WebSocketServer } from 'ws';

const GROQ_URL = 'https://api.groq.com/openai/v1/audio/transcriptions';
const GROQ_MODEL = 'whisper-large-v3-turbo';
const SAMPLE_RATE = 16000;
const SEGMENT_SAMPLES = SAMPLE_RATE * 3;
const MAX_SESSION_MS = 60_000;

function encodeWav(float32Samples) {
  // Build a minimal WAV (PCM 16-bit mono) container.
  const int16 = new Int16Array(float32Samples.length);
  for (let i = 0; i < float32Samples.length; i++) {
    const s = Math.max(-1, Math.min(1, float32Samples[i]));
    int16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
  }
  const dataSize = int16.byteLength;
  const buf = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buf);
  const writeStr = (offset, s) => {
    for (let i = 0; i < s.length; i++) view.setUint8(offset + i, s.charCodeAt(i));
  };
  writeStr(0, 'RIFF');
  view.setUint32(4, 36 + dataSize, true);
  writeStr(8, 'WAVE');
  writeStr(12, 'fmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);                       // PCM
  view.setUint16(22, 1, true);                       // mono
  view.setUint32(24, SAMPLE_RATE, true);
  view.setUint32(28, SAMPLE_RATE * 2, true);         // byte rate
  view.setUint16(32, 2, true);                       // block align
  view.setUint16(34, 16, true);                      // bits per sample
  writeStr(36, 'data');
  view.setUint32(40, dataSize, true);
  new Uint8Array(buf, 44).set(new Uint8Array(int16.buffer));
  return Buffer.from(buf);
}

async function transcribeWav(wavBuffer) {
  const fd = new FormData();
  fd.append('file', new Blob([wavBuffer], { type: 'audio/wav' }), 'audio.wav');
  fd.append('model', GROQ_MODEL);
  fd.append('response_format', 'json');
  fd.append('temperature', '0');

  const res = await fetch(GROQ_URL, {
    method: 'POST',
    headers: { Authorization: `Bearer ${process.env.GROQ_API_KEY}` },
    body: fd,
  });
  if (!res.ok) {
    const body = await res.text();
    const err = new Error(`groq ${res.status}: ${body.slice(0, 200)}`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export default function handler(req, res) {
  // Vercel exposes a raw socket on req for WS upgrade.
  if (req.headers.upgrade !== 'websocket') {
    res.status(426).send('Upgrade required');
    return;
  }

  const wss = new WebSocketServer({ noServer: true });
  wss.handleUpgrade(req, req.socket, Buffer.alloc(0), (ws) => {
    let pending = [];
    let pendingSamples = 0;
    let transcript = '';
    const start = Date.now();
    let inflight = Promise.resolve();

    const flush = (isFinal) => {
      if (pendingSamples === 0) return;
      const merged = new Float32Array(pendingSamples);
      let off = 0;
      for (const c of pending) { merged.set(c, off); off += c.length; }
      pending = [];
      pendingSamples = 0;
      const wav = encodeWav(merged);
      inflight = inflight.then(async () => {
        try {
          const { text } = await transcribeWav(wav);
          const t = (text || '').trim();
          if (!t) return;
          transcript = transcript ? `${transcript} ${t}` : t;
          ws.send(JSON.stringify({
            type: isFinal ? 'final' : 'partial',
            text: t,
            transcript,
          }));
        } catch (e) {
          if (e.status === 429) {
            ws.send(JSON.stringify({
              type: 'error',
              message: 'Demo daily quota reached. Please try again tomorrow.',
            }));
          } else {
            ws.send(JSON.stringify({
              type: 'error',
              message: 'Transcription service unavailable.',
            }));
          }
        }
      });
    };

    ws.on('message', (data, isBinary) => {
      if (Date.now() - start > MAX_SESSION_MS) {
        ws.send(JSON.stringify({ type: 'error', message: 'Session limit reached (60s).' }));
        ws.close();
        return;
      }
      if (isBinary) {
        const f32 = new Float32Array(
          data.buffer, data.byteOffset, data.byteLength / 4
        );
        pending.push(f32);
        pendingSamples += f32.length;
        if (pendingSamples >= SEGMENT_SAMPLES) flush(false);
      } else {
        try {
          const msg = JSON.parse(data.toString());
          if (msg.type === 'end') {
            flush(true);
            inflight.finally(() => ws.close());
          }
        } catch {}
      }
    });

    ws.on('close', () => { /* nothing to clean up */ });
  });
}

export const config = { api: { bodyParser: false } };
```

`package.json`:
```json
{
  "name": "transcriber-demo",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "dependencies": {
    "ws": "8.18.0"
  }
}
```

Same behavior, no Python on the server. Frontend code (Phase C) doesn't change at all — same WebSocket protocol.

---

## Phase C — Frontend (3-4 hours)

### C.1 Decision: vanilla JS or React `[YOU]`
For a demo this small, vanilla HTML + JS + CSS in `frontend/` is faster to ship and has no build step. React makes sense if you plan to extend the UI; for "click button, speak, see text," vanilla wins. I'll write vanilla here.

If you want React, scaffold with Vite (`npm create vite@latest`), keep the same WebSocket logic, build into `public/`.

### C.2 `frontend/index.html` `[CC]`
```html
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Hinglish Live Transcription — Demo</title>
<link rel="stylesheet" href="/style.css" />
</head>
<body>
  <main>
    <header>
      <h1>Hinglish Live Transcription</h1>
      <p class="subtitle">
        Speak in Hindi, English, or both. Powered by Whisper Large v3 Turbo via Groq.
      </p>
    </header>

    <section class="controls">
      <button id="recordBtn" class="primary">Start recording</button>
      <span id="status" class="status">Idle</span>
    </section>

    <section class="transcript-wrap">
      <p class="hint">Transcript will appear here as you speak.</p>
      <div id="transcript" aria-live="polite"></div>
      <div id="partial" class="partial"></div>
    </section>

    <footer>
      <p>
        Demo limits: 60 seconds per session. Source: <a href="https://github.com/Trishna2005Das/transcriber" target="_blank" rel="noopener">GitHub</a>.
      </p>
    </footer>
  </main>
  <script src="/app.js" type="module"></script>
</body>
</html>
```

### C.3 `frontend/app.js` `[CC]`
The hard part. Get the mic, downsample to 16kHz, send Float32 over WebSocket.

```javascript
// app.js — capture mic, downsample to 16kHz Float32, stream over WebSocket.

const TARGET_SAMPLE_RATE = 16000;
const WS_URL = (() => {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${location.host}/api/ws`;
})();

const btn = document.getElementById('recordBtn');
const status = document.getElementById('status');
const transcriptEl = document.getElementById('transcript');
const partialEl = document.getElementById('partial');

let ws = null;
let audioCtx = null;
let mediaStream = null;
let processorNode = null;
let recording = false;

function setStatus(text, cls = '') {
  status.textContent = text;
  status.className = `status ${cls}`;
}

/**
 * Linear-interpolation downsampler. Browser AudioContext typically produces
 * 48000 Hz; Whisper expects 16000 Hz. Doing this on the client saves 3× bandwidth.
 *
 * For higher quality you'd use a proper FIR low-pass + decimation, but for
 * speech up to ~8kHz of useful content, linear interp is fine and free.
 */
function downsampleTo16k(input, inputSampleRate) {
  if (inputSampleRate === TARGET_SAMPLE_RATE) return input;
  const ratio = inputSampleRate / TARGET_SAMPLE_RATE;
  const outLength = Math.floor(input.length / ratio);
  const out = new Float32Array(outLength);
  for (let i = 0; i < outLength; i++) {
    const idx = i * ratio;
    const lo = Math.floor(idx);
    const hi = Math.min(lo + 1, input.length - 1);
    const frac = idx - lo;
    out[i] = input[lo] * (1 - frac) + input[hi] * frac;
  }
  return out;
}

async function startRecording() {
  setStatus('Connecting…', 'busy');

  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
  } catch (e) {
    setStatus('Microphone permission denied', 'error');
    return;
  }

  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  const source = audioCtx.createMediaStreamSource(mediaStream);

  // ScriptProcessorNode is deprecated but universally supported. AudioWorklet
  // is the modern path; for a college demo, the simpler API wins.
  processorNode = audioCtx.createScriptProcessor(4096, 1, 1);
  source.connect(processorNode);
  processorNode.connect(audioCtx.destination);

  ws = new WebSocket(WS_URL);
  ws.binaryType = 'arraybuffer';

  ws.addEventListener('open', () => {
    setStatus('Listening… speak now', 'live');
    recording = true;
    btn.textContent = 'Stop';
  });

  ws.addEventListener('message', (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }

    if (msg.type === 'partial' || msg.type === 'final') {
      // For a demo we show one growing transcript; partials and finals
      // are functionally similar here since we don't have streaming Whisper.
      transcriptEl.textContent = msg.transcript || msg.text;
      partialEl.textContent = '';
    } else if (msg.type === 'error') {
      setStatus(msg.message, 'error');
      stopRecording();
    }
  });

  ws.addEventListener('close', () => {
    if (recording) {
      setStatus('Disconnected', 'error');
      stopRecording();
    }
  });

  ws.addEventListener('error', () => {
    setStatus('Connection error', 'error');
  });

  processorNode.onaudioprocess = (event) => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    const input = event.inputBuffer.getChannelData(0);
    const downsampled = downsampleTo16k(input, audioCtx.sampleRate);
    ws.send(downsampled.buffer);
  };
}

function stopRecording() {
  recording = false;
  btn.textContent = 'Start recording';

  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'end' }));
    // Give the server a moment to send the final segment.
    setTimeout(() => ws.close(), 500);
  }
  if (processorNode) { processorNode.disconnect(); processorNode = null; }
  if (mediaStream) {
    mediaStream.getTracks().forEach((t) => t.stop());
    mediaStream = null;
  }
  if (audioCtx) { audioCtx.close(); audioCtx = null; }

  setStatus('Idle');
}

btn.addEventListener('click', () => {
  if (recording) stopRecording();
  else startRecording();
});
```

Notes on choices:

- **`ScriptProcessorNode` over `AudioWorklet`.** Worklet is the right answer for production (runs off the main thread, lower jitter), but requires a separate JS module loaded via `audioWorklet.addModule()`. For a demo, the deprecated API works in every browser and saves 100 lines of plumbing.
- **Linear interp downsampling.** Aliasing exists in theory; in practice, the browser's `getUserMedia` already applies a low-pass for noise suppression. Don't over-engineer this.
- **`echoCancellation` + `noiseSuppression`.** Free quality boost from the browser. Especially helps recruiters on a laptop mic in a coffee shop.
- **`partial` and `final` look the same.** Groq doesn't stream Whisper output token-by-token; you only get full segments. The dual message type is forward-compat for when you swap to a streaming ASR later.

### C.4 `frontend/style.css` `[CC]`
Keep it readable and minimal — recruiters skim. Three colors, system font, no animations longer than 200ms.

```css
:root {
  --bg: #0f1419;
  --fg: #e6e1cf;
  --accent: #ffa759;
  --muted: #5c6773;
  --error: #f07178;
  --live: #91b362;
}

* { box-sizing: border-box; }

body {
  margin: 0;
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  background: var(--bg);
  color: var(--fg);
  line-height: 1.5;
}

main {
  max-width: 720px;
  margin: 0 auto;
  padding: 3rem 1.5rem;
}

header h1 {
  font-size: 1.75rem;
  margin: 0 0 0.5rem;
}

.subtitle {
  color: var(--muted);
  margin: 0 0 2.5rem;
}

.controls {
  display: flex;
  align-items: center;
  gap: 1rem;
  margin-bottom: 2rem;
}

button.primary {
  background: var(--accent);
  color: var(--bg);
  border: none;
  padding: 0.75rem 1.5rem;
  border-radius: 6px;
  font-size: 1rem;
  font-weight: 600;
  cursor: pointer;
  transition: opacity 150ms;
}
button.primary:hover { opacity: 0.85; }

.status {
  color: var(--muted);
  font-size: 0.9rem;
}
.status.live { color: var(--live); }
.status.busy { color: var(--accent); }
.status.error { color: var(--error); }

.transcript-wrap {
  background: rgba(255, 255, 255, 0.03);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 8px;
  padding: 1.5rem;
  min-height: 200px;
}

.hint { color: var(--muted); margin: 0 0 1rem; font-style: italic; }

#transcript {
  font-size: 1.15rem;
  white-space: pre-wrap;
}

.partial {
  color: var(--muted);
  font-style: italic;
  margin-top: 0.5rem;
}

footer {
  margin-top: 3rem;
  color: var(--muted);
  font-size: 0.85rem;
}
footer a { color: var(--accent); }
```

### C.5 Build step `[CC]`
For vanilla, "build" = `cp frontend/* public/`. Add a `Makefile`:

```make
.PHONY: build
build:
	mkdir -p public
	cp frontend/*.html frontend/*.js frontend/*.css public/

.PHONY: dev
dev:
	uvicorn api.index:app --reload --port 8000
```

Vercel will run `cp` at build time via `vercel.json` or you can commit the contents of `public/` directly. For simplicity, commit `public/` — the duplication is fine for a 3-file frontend.

---

## Phase D — Deploy (1 hour)

### D.1 Groq API key `[OPS][YOU]`
1. Sign up at `console.groq.com` (no credit card, email or Google sign-in).
2. Create an API key. Copy it once — Groq doesn't show it again.
3. Keep it out of git. `.env.example` in repo lists `GROQ_API_KEY=` with no value.

### D.2 Vercel setup `[OPS][YOU]`
1. Sign up at `vercel.com` with GitHub.
2. "Add New Project" → import the `Trishna2005Das/transcriber` repo.
3. **Critical:** in project settings, set the production branch to `demo`, not `main`. This keeps deploys isolated to your demo branch and prevents `develop` from accidentally deploying.
4. Environment Variables → add `GROQ_API_KEY` with your Groq key. Mark it production.
5. Framework Preset: "Other" (don't let Vercel guess).
6. Deploy. The first deploy will fail or 404 if you haven't pushed `vercel.json` yet — that's fine.

### D.3 First deploy verification `[CC]`
After push:
1. Visit `https://transcriber-<hash>.vercel.app/api/health` → expect `{"status": "ok"}`. This proves Vercel routing works.
2. Visit `https://transcriber-<hash>.vercel.app/` → expect the HTML page.
3. Open browser devtools network tab → click Start Recording → expect a WS connection to `/api/ws` upgrade to 101.
4. Speak. Within ~3-4 seconds the first transcript should appear.

If any of these fail, the §G troubleshooting section covers the common ones.

### D.4 Custom subdomain via Hostinger `[OPS][YOU]`
You said you'll handle the DNS yourself. Standard CNAME pattern:

- In Hostinger DNS for `cyrussaas.com`, add a CNAME record:
  - Host: `transcriber`
  - Type: `CNAME`
  - Value: `cname.vercel-dns.com` (Vercel's canonical CNAME target as of 2026 — verify in your Vercel project's Domains tab; it will tell you exactly what to point at)
  - TTL: default
- In Vercel project Domains → Add → `transcriber.cyrussaas.com`. Vercel auto-provisions a Let's Encrypt cert in ~5-30 minutes.

If you'd rather have Hostinger just do an HTTP 301 redirect to the raw `vercel.app` URL, that works too — but the CNAME approach is cleaner (no redirect chain in the address bar) and the SSL cert is free.

---

## Phase E — Hardening for public exposure (1-2 hours)

A few things between "it works for me" and "it survives a recruiter sharing the link in a WhatsApp group of 50 people":

### E.1 Per-IP rate limit `[CC]`
Without this, one bad actor can drain your 2000/day Groq quota in minutes. Vercel serverless has no built-in per-IP limit, so do it in code.

For Node (Path 1), use an in-memory `Map` keyed by `req.headers['x-forwarded-for']`. In-memory state across Vercel invocations is unreliable (each cold start is a fresh process), but for rate-limiting it's actually *fine* because limits aren't security-critical — a sliding window over the last N seconds within one warm Lambda is enough to throttle a single attacker hitting the same warm instance. For something more robust, use Upstash Redis (free tier: 10k commands/day).

Quick version, no Redis:
```javascript
const ipBucket = new Map();  // ip → [timestamps]
const PER_IP_LIMIT = 5;       // 5 sessions per IP per hour
const WINDOW_MS = 3600_000;

function rateLimitOk(ip) {
  const now = Date.now();
  const hits = (ipBucket.get(ip) || []).filter(t => now - t < WINDOW_MS);
  if (hits.length >= PER_IP_LIMIT) return false;
  hits.push(now);
  ipBucket.set(ip, hits);
  return true;
}
```

Add this check before `wss.handleUpgrade`. Reject with 429 if exceeded.

### E.2 Bot detection (cheap) `[CC]`
Add Cloudflare Turnstile (free, no UI most of the time) on the page before the WebSocket can connect. One JS snippet + a token verification call on the backend. Skips for known humans, challenges suspected bots.

For a demo this is probably overkill, but worth knowing about if you actually see abuse.

### E.3 README that ships with the deployment `[CC]`
The clickable URL drives traffic to a page where the *next* thing they want is "show me the code." Make `README.md` on `demo` branch:

- Short pitch (one paragraph)
- Live URL
- A GIF or 10-second screen recording of it working
- Tech stack (one sentence each: Vercel, Node WS handler, Groq Whisper, vanilla JS frontend)
- Link to the production branch (`develop`) and the production runbook
- Why two branches (link to `BRANCH_PURPOSE.md`)
- Honest limits (60s/session, 5 sessions/IP/hour, ~2000 total transcriptions/day shared across all visitors)

This README is doing as much work as the demo itself. A recruiter who lands on the demo URL, then GitHub, then sees a clean README with an architecture diagram and a *separate* production-grade branch with a real runbook — that's the resume signal. The live demo is the bait; the repo structure is the catch.

### E.4 Add a "What I'd do for production" link `[YOU]`
Inside the demo page footer, link to the runbook on the `develop` branch (the long one I gave you previously). Frame it as:
> "This is the demo version. For the production architecture (multi-tenant, observability, billing, on-prem deploy), see the project roadmap →"

Recruiters reading this will form the right mental model: *student who can ship a demo AND think about productionization*. That's the whole point of the dual-branch strategy.

---

## Phase F — What you should NOT do

Calling these out because they're tempting and they'll cost you a weekend each:

1. **Don't self-host Whisper on Render free.** You'll spend 2 days debugging why 512MB RAM and 0.1 CPU can't load `tiny` reliably, then another day fighting cold starts, then give up. Groq does it 200× faster than your machine would on a paid GPU.
2. **Don't add the agent loop to the demo.** "It'd be cool if it also talks back!" — yes, and it'd also need TTS hosting, LLM API costs, and 3× the latency budget. Demo is one thing done excellently.
3. **Don't add user accounts.** No login, no DB, no Stripe. The demo is anonymous-only. Adding auth doubles complexity and adds zero recruiter signal.
4. **Don't run a keep-alive cron** if you go with Render free (Path 2). It works, but it's bad engineering culture and Render is starting to crack down on it. Vercel doesn't have this problem at all.
5. **Don't merge `demo` into `develop` to "share improvements."** They're different products. Port specific files by hand if needed. The branches will diverge — that's the point.
6. **Don't put your Hinglish-tuned model in the demo.** It's a research artifact; demo it on the GitHub README with WER numbers and a download link. The live URL uses Groq because Groq is reliable. Be honest about this in your README — recruiters respect engineers who picked the right tool, not the most heroic tool.

---

## Phase G — Troubleshooting (the things that will go wrong)

### G.1 WebSocket connects then immediately closes with code 1006
99% chance: Vercel's Python runtime, which doesn't support WS. Switch to Path 1 (Node).

### G.2 "GROQ_API_KEY not set" in logs
Vercel env vars are scoped to environments (production, preview, development). Make sure you set it for **all three**, not just production. Redeploy after adding.

### G.3 Audio chunks arrive but transcripts never come back
Check Groq API key, then check the network panel for the outbound POST to `api.groq.com`. Common cause: hitting daily limit (429), which the code handles, but logs only show it if you wired the logger correctly. Add `console.error` on the catch path.

### G.4 Transcript shows "Thanks for watching!" on silence
Whisper hallucination. Fix: drop the segment if Groq's response duration is shorter than the audio you sent (means silence padded). Or compare against a known hallucination blocklist. Or just send a no-op response when text matches one of these patterns — it's a demo, perfect filtering isn't needed.

### G.5 Recruiter on iPhone Safari: nothing happens when they tap "Start"
Safari requires `getUserMedia` to be called from a user gesture (which a click is) **and** requires HTTPS (which Vercel provides). What's left? `AudioContext` may need explicit resume after creation in Safari. Add `await audioCtx.resume();` right after `new AudioContext()`.

### G.6 First request takes 5 seconds
Cold start. Vercel keeps functions warm for ~5 minutes of activity, then evicts. A recruiter who clicks at 3am hits a cold one. Two mitigations:
- The frontend's `/api/health` ping on page load warms the Python/Node lambda before the user clicks record. One line in `app.js`: `fetch('/api/health')` on page load.
- Or accept the 1-2s cold start — it's bounded and acceptable.

### G.7 The mic light stays on after closing the tab
Bug in stop logic — `mediaStream.getTracks().forEach(t => t.stop())` is the right call but only fires if `stopRecording()` runs. Closing the tab abruptly skips it. Add `window.addEventListener('beforeunload', stopRecording)`.

---

## Appendix: file-by-file ticket list for Claude Code

Hand this to your local Claude Code session as the execution order.

### Sprint D-1: Branch setup
1. `chore(demo): create demo branch from main, push to origin`
2. `docs(demo): add BRANCH_PURPOSE.md`
3. `chore(demo): strip agent/LLM/TTS/local-Whisper modules; .gitignore weights and venvs`

### Sprint D-2: Backend (Node path, Phase B Path 1)
4. `feat(demo): add api/ws.js with Groq Whisper proxy and 60s session cap`
5. `feat(demo): add package.json with ws dep, vercel.json with build/route config`
6. `feat(demo): add /api/health endpoint and structured error responses on 429`

### Sprint D-3: Frontend
7. `feat(demo): add frontend/index.html, app.js (mic capture + downsample + WS), style.css`
8. `chore(demo): copy frontend assets to public/ via Makefile build target`
9. `feat(demo): warm-up ping to /api/health on page load`

### Sprint D-4: Deploy + harden
10. `[OPS] create Vercel project, set production branch=demo, add GROQ_API_KEY env var`
11. `feat(demo): in-memory per-IP rate limit (5 sessions/hour)`
12. `feat(demo): hallucination blocklist filter for known Whisper artifacts`
13. `docs(demo): polished README.md with demo URL, GIF, architecture, link to production runbook`

### Sprint D-5: Custom domain (only after demo works on raw Vercel URL)
14. `[OPS] add transcriber.cyrussaas.com CNAME at Hostinger, configure in Vercel`
15. `docs(demo): update README with custom domain, verify SSL is live`

---

*Total effort budget: one focused weekend (~16 hours) if Claude Code does the execution and you do the OPS steps in parallel. If you're stuck for more than 2 hours on any single ticket, stop and ask — the problem is almost certainly an environment quirk, not a logic bug.*
