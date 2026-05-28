// api/transcribe.js - POST a WAV chunk, get a transcript back.
//
// Why HTTP instead of WebSocket:
//   Vercel Node serverless does not forward WS upgrade frames to the
//   function - the platform terminates the connection at the edge.
//   `ws.handleUpgrade` works on a long-lived Node server, not here.
//   Edge-runtime WebSockets exist but use a different API; for a
//   3 s-per-chunk demo, HTTP POST is the simpler and more reliable path.
//
// Request:
//   POST /api/transcribe
//   Content-Type: audio/wav
//   Body: WAV bytes (PCM 16, mono, 16 kHz - encoded by the browser)
//
// Response (200):
//   { "text": "..." }
//
// Errors:
//   400 - missing/empty body
//   429 - Groq daily quota or our per-IP limit hit
//   500 - Groq other / GROQ_API_KEY missing
//
// The Groq language hint is intentionally absent - Hinglish is
// code-switching by definition; forcing 'hi' transliterates English,
// forcing 'en' drops Hindi. Auto-detect is the right trade-off here.
// `temperature=0` also intentional: cuts down on Whisper's well-known
// "Thanks for watching!" silence hallucination.

const GROQ_URL = 'https://api.groq.com/openai/v1/audio/transcriptions';
const GROQ_MODEL = 'whisper-large-v3-turbo';

// Per-IP rate limit. In-memory and therefore PER-WARM-LAMBDA. Vercel may
// run multiple concurrent containers; a determined attacker gets
// PER_IP_LIMIT × concurrent_containers / hour. Good enough for a demo;
// upgrade to Upstash Redis when abuse appears.
const PER_IP_LIMIT = 60;                         // 60 chunks / IP / hour
const PER_IP_WINDOW_MS = 3_600_000;
const ipBucket = new Map();

// Same conservative hallucination blocklist as the previous WS handler.
// Full-string match, case-insensitive - letting "thanks" inside a real
// sentence through is more important than catching every artefact.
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
  /^you$/i,
];

function clientIp(req) {
  const xff = req.headers['x-forwarded-for'];
  if (typeof xff === 'string' && xff.length > 0) return xff.split(',')[0].trim();
  return req.socket?.remoteAddress || 'unknown';
}

function rateLimitOk(ip) {
  const now = Date.now();
  const hits = (ipBucket.get(ip) || []).filter((t) => now - t < PER_IP_WINDOW_MS);
  if (hits.length >= PER_IP_LIMIT) {
    ipBucket.set(ip, hits);
    return false;
  }
  hits.push(now);
  ipBucket.set(ip, hits);
  return true;
}

function isHallucination(text) {
  const trimmed = (text || '').trim();
  if (!trimmed) return true;
  return HALLUCINATION_PATTERNS.some((re) => re.test(trimmed));
}

/** Read the entire request body as a Buffer. */
async function readBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let bytes = 0;
    const MAX = 4 * 1024 * 1024;     // 4 MB; Vercel Hobby limit is 4.5 MB
    req.on('data', (c) => {
      bytes += c.length;
      if (bytes > MAX) {
        reject(Object.assign(new Error('payload too large'), { status: 413 }));
        req.destroy();
        return;
      }
      chunks.push(c);
    });
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    res.setHeader('Allow', 'POST');
    res.status(405).json({ error: 'POST only' });
    return;
  }

  const ip = clientIp(req);
  if (!rateLimitOk(ip)) {
    res.status(429).json({
      error: 'Demo rate limit (60 chunks / IP / hour). Try again later.',
    });
    return;
  }

  const apiKey = process.env.GROQ_API_KEY;
  if (!apiKey) {
    res.status(500).json({ error: 'GROQ_API_KEY not configured on the server.' });
    return;
  }

  let body;
  try {
    body = await readBody(req);
  } catch (e) {
    res.status(e.status || 400).json({ error: e.message || 'failed to read body' });
    return;
  }

  if (!body || body.length === 0) {
    res.status(400).json({ error: 'empty body' });
    return;
  }

  // Forward to Groq.
  const fd = new FormData();
  fd.append('file', new Blob([body], { type: 'audio/wav' }), 'audio.wav');
  fd.append('model', GROQ_MODEL);
  fd.append('response_format', 'json');
  fd.append('temperature', '0');

  let groqRes;
  try {
    groqRes = await fetch(GROQ_URL, {
      method: 'POST',
      headers: { Authorization: `Bearer ${apiKey}` },
      body: fd,
    });
  } catch (e) {
    // eslint-disable-next-line no-console
    console.error('groq_fetch_failed', e.message);
    res.status(502).json({ error: 'Upstream transcription service unreachable.' });
    return;
  }

  if (!groqRes.ok) {
    const upstreamBody = await groqRes.text();
    // eslint-disable-next-line no-console
    console.warn('groq_non_2xx', { status: groqRes.status, body: upstreamBody.slice(0, 200) });
    if (groqRes.status === 429) {
      res.status(429).json({
        error: 'Demo daily quota reached. Please try again tomorrow.',
      });
      return;
    }
    res.status(502).json({ error: 'Transcription service unavailable.' });
    return;
  }

  const payload = await groqRes.json();
  const text = (payload.text || '').trim();

  if (!text || isHallucination(text)) {
    // 200 with empty text - the client treats this as "nothing to append".
    res.status(200).json({ text: '' });
    return;
  }

  res.status(200).json({ text });
}

export const config = {
  api: { bodyParser: false },        // raw bytes, please
  maxDuration: 15,                    // one Groq call should finish well under this
};
