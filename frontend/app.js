// app.js — capture mic, downsample to 16 kHz Float32, stream over WebSocket.
//
// Protocol matches api/ws.js: binary frames are raw Float32 LE PCM @ 16 kHz
// mono; text frames are JSON {"type":"end"} on session close.

const TARGET_SAMPLE_RATE = 16000;
const WS_URL = (() => {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${location.host}/api/ws`;
})();

const btn = document.getElementById('recordBtn');
const statusEl = document.getElementById('status');
const transcriptEl = document.getElementById('transcript');
const partialEl = document.getElementById('partial');

let ws = null;
let audioCtx = null;
let mediaStream = null;
let processorNode = null;
let recording = false;

function setStatus(text, cls = '') {
  statusEl.textContent = text;
  statusEl.className = `status ${cls}`;
}

/**
 * Linear-interpolation downsampler. Browser AudioContext typically produces
 * 48 000 Hz; Whisper expects 16 000 Hz. Doing this on the client cuts
 * bandwidth 3× and saves the server a step.
 *
 * For higher quality you'd use a proper FIR low-pass + decimation, but
 * speech content tops out below 8 kHz so aliasing is largely cosmetic,
 * and the browser's `noiseSuppression: true` already applies a low-pass
 * upstream of us.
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
  } catch (_e) {
    setStatus('Microphone permission denied', 'error');
    return;
  }

  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  // Safari requires an explicit resume after AudioContext creation, even
  // when triggered by a user gesture (runbook §G.5).
  if (audioCtx.state === 'suspended') {
    try { await audioCtx.resume(); } catch { /* best effort */ }
  }

  const source = audioCtx.createMediaStreamSource(mediaStream);

  // ScriptProcessorNode is deprecated but universally supported. AudioWorklet
  // is the production-correct path; for a college-project demo, the simpler
  // API saves a separate module load and a hundred lines of plumbing.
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
      // Groq doesn't stream tokens, so `partial` and `final` are functionally
      // identical here. Kept as separate types for forward-compat with a
      // streaming ASR backend later.
      transcriptEl.textContent = msg.transcript || msg.text || '';
      partialEl.textContent = '';
    } else if (msg.type === 'error') {
      setStatus(msg.message || 'Error', 'error');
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
    try { ws.send(JSON.stringify({ type: 'end' })); } catch { /* ignore */ }
    // Give the server a moment to flush the tail segment before closing.
    setTimeout(() => {
      try { ws.close(); } catch { /* ignore */ }
    }, 500);
  }
  if (processorNode) { processorNode.disconnect(); processorNode = null; }
  if (mediaStream) {
    mediaStream.getTracks().forEach((t) => t.stop());
    mediaStream = null;
  }
  if (audioCtx) {
    audioCtx.close().catch(() => { /* already closed */ });
    audioCtx = null;
  }

  if (statusEl.className !== 'status error') {
    setStatus('Idle');
  }
}

btn.addEventListener('click', () => {
  if (recording) stopRecording();
  else startRecording();
});

// Make sure the mic indicator goes away if the tab is closed mid-recording
// (runbook §G.7).
window.addEventListener('beforeunload', () => {
  if (recording) stopRecording();
});

// Warm up the Vercel Lambda before the user clicks. Without this, the first
// /api/ws upgrade pays a 1–2 s Node cold start (runbook §G.6).
fetch('/api/health').catch(() => { /* a failed warm-up isn't fatal */ });
