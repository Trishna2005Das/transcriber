// api/ws.js — Vercel Node serverless WebSocket handler.
//
// Receives Float32 PCM @ 16 kHz mono from the browser, accumulates
// 3-second segments, wraps in WAV, sends to Groq's Whisper API, returns
// transcripts.
//
// Protocol (client → server):
//   Binary frames: raw Float32 PCM @ 16 kHz mono
//   Text frames:   JSON, currently only {"type":"end"}
//
// Protocol (server → client) — text only:
//   {"type":"partial", "text":"...", "transcript":"running total"}
//   {"type":"final",   "text":"...", "transcript":"running total"}
//   {"type":"error",   "message":"..."}

import { WebSocketServer } from 'ws';

const GROQ_URL = 'https://api.groq.com/openai/v1/audio/transcriptions';
const GROQ_MODEL = 'whisper-large-v3-turbo';
const SAMPLE_RATE = 16000;
const SEGMENT_SAMPLES = SAMPLE_RATE * 3;       // ~3 s per Groq request
const MAX_SESSION_MS = 60_000;                  // 60 s hard cap per connection

// Per-IP rate limit. In-memory and therefore PER-WARM-LAMBDA — Vercel may
// spin up multiple concurrent containers, so a determined attacker can get
// PER_IP_LIMIT × <containers> sessions/hour. Good enough for a demo; upgrade
// to Upstash Redis if it ever matters (the runbook flags this in §E.1).
const PER_IP_LIMIT = 5;
const PER_IP_WINDOW_MS = 3_600_000;             // 1 hour
const ipBucket = new Map();                     // ip → number[] of session-open timestamps (ms)

// Whisper hallucinates familiar YouTube-style strings on silence — these
// are the worst offenders across English, the only ones common enough to
// hard-block. Don't extend without evidence; a too-aggressive blocklist
// will eat real utterances ("thanks" is a real word).
const HALLUCINATION_PATTERNS = [
  /^thanks?\s+for\s+watching[.!]?$/i,
  /^thank\s+you\s+for\s+watching[.!]?$/i,
  /^thanks?\s+for\s+watching\b.*\bsubscribe/i,
  /^please\s+subscribe[.!]?$/i,
  /^(don'?t\s+forget\s+to\s+)?(like|subscribe)(\s+and\s+(like|subscribe))?[.!]?$/i,
  /^see\s+you\s+(in\s+the\s+)?next\s+video[.!]?$/i,
  /^bye[.!]?$/i,
  /^♪+$/,
  /^\[?music\]?$/i,
  /^you$/i,                                     // common silence artefact
];

function isHallucination(text) {
  const trimmed = (text || '').trim();
  if (!trimmed) return true;
  return HALLUCINATION_PATTERNS.some((re) => re.test(trimmed));
}

function clientIp(req) {
  // Vercel sets x-forwarded-for; first hop is the original client.
  const xff = req.headers['x-forwarded-for'];
  if (typeof xff === 'string' && xff.length > 0) return xff.split(',')[0].trim();
  return req.socket?.remoteAddress || 'unknown';
}

function rateLimitOk(ip) {
  const now = Date.now();
  const hits = (ipBucket.get(ip) || []).filter((t) => now - t < PER_IP_WINDOW_MS);
  if (hits.length >= PER_IP_LIMIT) {
    ipBucket.set(ip, hits);  // preserve trimmed history
    return false;
  }
  hits.push(now);
  ipBucket.set(ip, hits);
  return true;
}

// Reuse one WebSocketServer across warm Lambda invocations.
const wss = new WebSocketServer({ noServer: true });

/**
 * Wrap a Float32Array of mono 16 kHz samples in a minimal PCM-16 WAV
 * container. Groq accepts WAV/MP3/M4A/FLAC/OGG/WebM; WAV is the cheapest
 * to produce on the server.
 */
function encodeWav(float32Samples) {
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
  view.setUint16(20, 1, true);                    // PCM
  view.setUint16(22, 1, true);                    // mono
  view.setUint32(24, SAMPLE_RATE, true);
  view.setUint32(28, SAMPLE_RATE * 2, true);      // byte rate (sample_rate * block_align)
  view.setUint16(32, 2, true);                    // block align (bytes per sample frame)
  view.setUint16(34, 16, true);                   // bits per sample
  writeStr(36, 'data');
  view.setUint32(40, dataSize, true);
  new Uint8Array(buf, 44).set(new Uint8Array(int16.buffer));
  return Buffer.from(buf);
}

/**
 * POST a WAV buffer to Groq's Whisper endpoint.
 *
 * temperature=0 is deliberate. Whisper's well-known hallucination on
 * silence ("Thanks for watching!" etc) gets worse with non-zero
 * temperature; for a demo where silence between utterances is common,
 * lock it down.
 *
 * No `language` param — Hinglish is code-switching by definition.
 * Forcing 'hi' makes Whisper transliterate English; forcing 'en' makes
 * it drop Hindi. Auto-detect is the right trade-off here.
 */
async function transcribeWav(wavBuffer) {
  const apiKey = process.env.GROQ_API_KEY;
  if (!apiKey) {
    const err = new Error('GROQ_API_KEY not set on the Vercel project');
    err.status = 500;
    throw err;
  }

  const fd = new FormData();
  fd.append('file', new Blob([wavBuffer], { type: 'audio/wav' }), 'audio.wav');
  fd.append('model', GROQ_MODEL);
  fd.append('response_format', 'json');
  fd.append('temperature', '0');

  const res = await fetch(GROQ_URL, {
    method: 'POST',
    headers: { Authorization: `Bearer ${apiKey}` },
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
  if (req.headers.upgrade !== 'websocket') {
    res.status(426).send('Upgrade required');
    return;
  }

  const ip = clientIp(req);
  if (!rateLimitOk(ip)) {
    // 429 over the upgrade response: client sees a failed connect.
    res.status(429).send('Demo rate limit: 5 sessions per IP per hour. Try again later.');
    return;
  }

  wss.handleUpgrade(req, req.socket, Buffer.alloc(0), (ws) => {
    /** Pending Float32 chunks accumulating toward the next SEGMENT_SAMPLES. */
    let pending = [];
    let pendingSamples = 0;

    /** Running concatenated transcript across all segments in this session. */
    let transcript = '';

    /** Serialize Groq calls so out-of-order responses don't jumble the transcript. */
    let inflight = Promise.resolve();

    const start = Date.now();

    const flush = (isFinal) => {
      if (pendingSamples === 0) {
        if (isFinal) {
          // Nothing to flush but session is ending — make sure inflight settles.
        }
        return;
      }
      const merged = new Float32Array(pendingSamples);
      let off = 0;
      for (const c of pending) { merged.set(c, off); off += c.length; }
      pending = [];
      pendingSamples = 0;

      const wav = encodeWav(merged);
      inflight = inflight.then(async () => {
        try {
          const result = await transcribeWav(wav);
          const text = (result.text || '').trim();
          if (!text) return;
          if (isHallucination(text)) {
            // eslint-disable-next-line no-console
            console.warn('hallucination_filtered', { text });
            return;
          }
          transcript = transcript ? `${transcript} ${text}` : text;
          if (ws.readyState === ws.OPEN) {
            ws.send(JSON.stringify({
              type: isFinal ? 'final' : 'partial',
              text,
              transcript,
            }));
          }
        } catch (e) {
          if (ws.readyState !== ws.OPEN) return;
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
          // eslint-disable-next-line no-console
          console.error('transcribe_failed', { status: e.status, message: e.message });
        }
      });
    };

    ws.on('message', (data, isBinary) => {
      // Session-duration cap.
      if (Date.now() - start > MAX_SESSION_MS) {
        try {
          ws.send(JSON.stringify({
            type: 'error',
            message: 'Session limit reached (60s). Refresh to start a new one.',
          }));
        } catch { /* ignore */ }
        ws.close();
        return;
      }

      if (isBinary) {
        // Each binary frame is raw Float32 little-endian PCM at 16 kHz.
        const f32 = new Float32Array(
          data.buffer, data.byteOffset, Math.floor(data.byteLength / 4),
        );
        // Copy: the underlying ArrayBuffer is reused by ws after the callback.
        pending.push(new Float32Array(f32));
        pendingSamples += f32.length;
        if (pendingSamples >= SEGMENT_SAMPLES) flush(false);
      } else {
        try {
          const msg = JSON.parse(data.toString());
          if (msg.type === 'end') {
            flush(true);
            inflight.finally(() => {
              try { ws.close(); } catch { /* ignore */ }
            });
          }
        } catch { /* malformed control frame; ignore */ }
      }
    });

    ws.on('close', () => {
      // Nothing to clean up — `pending` and `inflight` are GC'd with the closure.
    });
  });
}

export const config = {
  api: { bodyParser: false },
  // Vercel needs `maxDuration` on the Node runtime to allow a 60s WebSocket
  // session (default is shorter on the Hobby tier).
  maxDuration: 60,
};
