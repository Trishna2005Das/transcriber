// server/ws_handler.js - per-connection WebSocket logic.
//
// Protocol (client to server):
//   Binary frames: raw Float32 LE PCM @ 16 kHz mono
//   Text frames:   JSON {"type":"end"} on session close
//
// Protocol (server to client) - text JSON:
//   {"type":"partial","text":"<segment>","transcript":"<running total>"}
//   {"type":"final","text":"<tail>","transcript":"<running total>"}
//   {"type":"error","message":"..."}

import { encodeWav } from './audio.js';
import { transcribeWav } from './groq.js';
import { clientIp, rateLimitOk } from './rate_limit.js';
import { isHallucination } from './hallucination_filter.js';
import { romanizeHinglish } from './romanizer.js';

const SAMPLE_RATE = 16000;
// 5-second segments instead of 3 - more context lets Whisper disambiguate
// Hindi/English code-switches and trims its hallucination rate. Runbook
// D.2 names this "the single biggest lever". Costs ~2 s extra perceived
// latency on the first transcript chunk, which is acceptable for a demo
// where users speak in sentences, not single words.
const SEGMENT_SAMPLES = SAMPLE_RATE * 5;
const MAX_SESSION_MS = 60_000;                // 60 s hard cap per session

// Defence in depth: even if the client's silence gate misfires (different
// mic, no consent to noiseSuppression, etc.) the server skips Groq
// entirely on a too-quiet segment. Threshold lower than the client's
// because we are averaging over 5 s rather than ~85 ms - longer windows
// dilute the RMS.
const SEGMENT_RMS_FLOOR = 0.003;

function segmentRms(samples) {
  let sumSq = 0;
  for (let i = 0; i < samples.length; i++) sumSq += samples[i] * samples[i];
  return Math.sqrt(sumSq / samples.length);
}

export function handleWebSocket(ws, req) {
  const ip = clientIp(req);

  if (!rateLimitOk(ip)) {
    try {
      ws.send(
        JSON.stringify({
          type: 'error',
          message: 'Demo rate limit (5 sessions per IP per hour). Try again later.',
        }),
      );
    } catch {}
    ws.close(1008, 'rate-limited');
    return;
  }

  console.log(JSON.stringify({ event: 'ws_session_started', ip }));

  // Float32 chunks accumulating toward the next SEGMENT_SAMPLES flush.
  let pending = [];
  let pendingSamples = 0;
  let transcript = '';
  let inflight = Promise.resolve();
  const startedAt = Date.now();
  let closed = false;

  const safeSend = (obj) => {
    if (closed) return;
    if (ws.readyState !== ws.OPEN) return;
    try { ws.send(JSON.stringify(obj)); } catch {}
  };

  const flush = (isFinal) => {
    if (pendingSamples === 0) return;
    const merged = new Float32Array(pendingSamples);
    let off = 0;
    for (const c of pending) {
      merged.set(c, off);
      off += c.length;
    }
    pending = [];
    pendingSamples = 0;

    // Skip tiny tails (<300 ms) on session end - they hallucinate.
    if (isFinal && merged.length < SAMPLE_RATE * 0.3) return;

    // Defence in depth - skip Groq if the whole segment is silence.
    const rms = segmentRms(merged);
    if (rms < SEGMENT_RMS_FLOOR) {
      console.log(
        JSON.stringify({ event: 'segment_silence_skipped', rms: Number(rms.toFixed(5)) }),
      );
      return;
    }

    const wav = encodeWav(merged, SAMPLE_RATE);

    inflight = inflight.then(async () => {
      try {
        const result = await transcribeWav(wav);
        const raw = (result.text || '').trim();
        if (!raw) return;

        // Pipeline order matters:
        //   transcribe -> romanise -> hallucination check -> send.
        // The hallucination filter expects romanised (ASCII-Latin) text;
        // raw Devanagari would trip its non-ASCII ratio guard.
        const text = romanizeHinglish(raw);
        if (isHallucination(text)) {
          console.warn(JSON.stringify({ event: 'hallucination_filtered', text, raw }));
          return;
        }
        transcript = transcript ? `${transcript} ${text}` : text;
        safeSend({
          type: isFinal ? 'final' : 'partial',
          text,
          transcript,
        });
      } catch (e) {
        console.error(
          JSON.stringify({
            event: 'transcribe_failed',
            status: e.status,
            message: e.message,
          }),
        );
        if (e.status === 429) {
          safeSend({
            type: 'error',
            message: 'Demo daily quota reached. Please try again tomorrow.',
          });
        } else {
          safeSend({
            type: 'error',
            message: 'Transcription service unavailable.',
          });
        }
      }
    });
  };

  ws.on('message', (data, isBinary) => {
    // Hard session-duration cap.
    if (Date.now() - startedAt > MAX_SESSION_MS) {
      safeSend({
        type: 'error',
        message: 'Session limit reached (60s). Refresh to start a new one.',
      });
      ws.close(1000, 'session-cap');
      return;
    }

    if (isBinary) {
      // Each binary frame is raw Float32 little-endian PCM at 16 kHz.
      const f32 = new Float32Array(
        data.buffer,
        data.byteOffset,
        Math.floor(data.byteLength / 4),
      );
      // Copy - the underlying ArrayBuffer is reused after the callback.
      pending.push(new Float32Array(f32));
      pendingSamples += f32.length;
      if (pendingSamples >= SEGMENT_SAMPLES) flush(false);
    } else {
      try {
        const msg = JSON.parse(data.toString());
        if (msg.type === 'end') {
          flush(true);
          inflight.finally(() => {
            try { ws.close(1000, 'client-end'); } catch {}
          });
        }
      } catch {
        // Malformed control frame - ignore.
      }
    }
  });

  ws.on('close', () => {
    closed = true;
    console.log(JSON.stringify({ event: 'ws_session_closed', ip }));
  });

  ws.on('error', (err) => {
    console.error(JSON.stringify({ event: 'ws_error', message: err?.message }));
  });
}
