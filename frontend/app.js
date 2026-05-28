// app.js - capture mic, encode 3 s WAV chunks, POST to /api/transcribe.
//
// No WebSockets: Vercel Node serverless can't hold long-lived upgrade
// connections. HTTP POST per chunk gives us the same UX (the user sees
// transcripts appear ~3-4 s after they speak) and works on every
// hosting platform.

const TARGET_SAMPLE_RATE = 16000;
const SEGMENT_SECONDS = 3.0;
const SEGMENT_SAMPLES = TARGET_SAMPLE_RATE * SEGMENT_SECONDS;
const MAX_SESSION_S = 60;

// ---------- DOM ----------
const btn = document.getElementById('recordBtn');
const btnLabel = btn.querySelector('.record-btn__label');
const statusEl = document.getElementById('status');
const statusText = document.getElementById('statusText');
const timerEl = document.getElementById('timer');
const vizEl = document.querySelector('.viz');
const canvas = document.getElementById('waveform');
const transcriptEl = document.getElementById('transcript');
const partialEl = document.getElementById('partial');
const transcriptSection = document.querySelector('.transcript-section');

// ---------- State ----------
let recording = false;
let audioCtx = null;
let analyser = null;
let mediaStream = null;
let processorNode = null;
let pendingChunks = [];
let pendingSamples = 0;
let sessionStart = 0;
let timerInterval = null;
let inflight = Promise.resolve();
let inflightCount = 0;
let transcript = '';

// ---------- Helpers ----------

function setStatus(text, state = 'idle') {
  statusText.textContent = text;
  statusEl.dataset.state = state;
}

function setBtnState(state, label) {
  btn.dataset.state = state;
  if (label) btnLabel.textContent = label;
  btn.setAttribute('aria-label', label || btn.getAttribute('aria-label'));
}

function fmtTime(seconds) {
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${String(s).padStart(2, '0')}`;
}

function updateTimer() {
  const elapsed = (Date.now() - sessionStart) / 1000;
  timerEl.textContent = `${fmtTime(elapsed)} / ${fmtTime(MAX_SESSION_S)}`;
  if (elapsed >= MAX_SESSION_S) {
    stopRecording('Session limit reached (60s).');
  }
}

/**
 * Linear-interpolation downsampler. Browser AudioContext usually emits
 * 48 000 Hz; Whisper expects 16 000 Hz. Done on the client so we ship
 * 1/3 the bytes per chunk to the server.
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

/** Build a minimal PCM-16 WAV blob from a Float32Array of mono samples. */
function encodeWav(float32Samples, sampleRate = TARGET_SAMPLE_RATE) {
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
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  writeStr(36, 'data');
  view.setUint32(40, dataSize, true);
  new Uint8Array(buf, 44).set(new Uint8Array(int16.buffer));
  return new Blob([buf], { type: 'audio/wav' });
}

function appendTranscriptWords(text) {
  if (!text) return;
  transcriptSection.classList.add('has-content');
  // Fade each new word in. Don't animate spaces.
  const prefix = transcript ? ' ' : '';
  transcript = transcript ? `${transcript} ${text}` : text;
  const tokens = (prefix + text).split(/(\s+)/);
  for (const tok of tokens) {
    if (!tok) continue;
    if (/^\s+$/.test(tok)) {
      transcriptEl.append(document.createTextNode(tok));
    } else {
      const span = document.createElement('span');
      span.className = 'new-word';
      span.textContent = tok;
      transcriptEl.appendChild(span);
    }
  }
  // Auto-scroll the transcript area into view smoothly.
  transcriptEl.scrollIntoView({ behavior: 'smooth', block: 'end' });
}

function clearTranscript() {
  transcript = '';
  transcriptEl.textContent = '';
  partialEl.textContent = '';
  transcriptSection.classList.remove('has-content');
}

// ---------- Waveform visualisation ----------

let vizRaf = null;
function drawWaveform() {
  if (!analyser) return;
  const ctx2d = canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    ctx2d.scale(dpr, dpr);
  }

  const bufLen = analyser.fftSize;
  const data = new Float32Array(bufLen);
  analyser.getFloatTimeDomainData(data);

  ctx2d.clearRect(0, 0, w, h);

  // Mirrored bar visualizer: 64 bins, centred vertically, peak from data.
  const bins = 64;
  const binWidth = w / bins;
  const barW = Math.max(2, binWidth * 0.55);
  for (let i = 0; i < bins; i++) {
    const start = Math.floor((i * bufLen) / bins);
    const end = Math.floor(((i + 1) * bufLen) / bins);
    let peak = 0;
    for (let j = start; j < end; j++) {
      const v = Math.abs(data[j]);
      if (v > peak) peak = v;
    }
    // Soft floor so bars don't disappear entirely in silence.
    const amp = Math.max(peak * 1.6, 0.02);
    const barH = Math.min(amp * h * 0.9, h * 0.9);
    const x = i * binWidth + (binWidth - barW) / 2;
    const y = (h - barH) / 2;

    // Vertical gradient from accent to a cooler tone.
    const grad = ctx2d.createLinearGradient(0, y, 0, y + barH);
    grad.addColorStop(0, '#ffb979');
    grad.addColorStop(1, '#ff7a85');
    ctx2d.fillStyle = grad;
    ctx2d.beginPath();
    // Rounded-rect bars.
    const r = Math.min(barW / 2, barH / 2);
    ctx2d.roundRect(x, y, barW, barH, r);
    ctx2d.fill();
  }

  vizRaf = requestAnimationFrame(drawWaveform);
}

function startViz() {
  vizEl.classList.add('is-active');
  drawWaveform();
}
function stopViz() {
  vizEl.classList.remove('is-active');
  if (vizRaf) cancelAnimationFrame(vizRaf);
  vizRaf = null;
  const ctx2d = canvas.getContext('2d');
  ctx2d?.clearRect(0, 0, canvas.width, canvas.height);
}

// ---------- POST to /api/transcribe ----------

async function postChunk(blob) {
  inflightCount++;
  updateBusyState();
  // Chain on inflight so responses stay in-order on a fast network too.
  inflight = inflight.then(async () => {
    try {
      const res = await fetch('/api/transcribe', {
        method: 'POST',
        headers: { 'Content-Type': 'audio/wav' },
        body: blob,
      });
      if (!res.ok) {
        let detail;
        try { detail = (await res.json()).error; } catch { detail = res.statusText; }
        if (res.status === 429) {
          setStatus(detail || 'Rate limit hit. Try again later.', 'error');
        } else if (res.status === 401 || res.status === 500) {
          setStatus('Server misconfigured (GROQ_API_KEY).', 'error');
        } else if (res.status === 413) {
          setStatus('Audio chunk too large.', 'error');
        } else {
          setStatus(detail || 'Transcription failed.', 'error');
        }
        // Hard fail - stop recording so the user knows.
        if (res.status === 429 || res.status === 500) stopRecording();
        return;
      }
      const { text } = await res.json();
      if (text) appendTranscriptWords(text);
    } catch (e) {
      console.warn('transcribe_post_failed', e);
      setStatus('Network error.', 'error');
    } finally {
      inflightCount--;
      updateBusyState();
    }
  });
  return inflight;
}

function updateBusyState() {
  if (!recording) return;
  if (inflightCount > 0) {
    partialEl.textContent = 'transcribing';
  } else {
    partialEl.textContent = '';
  }
}

// ---------- Start / stop ----------

async function startRecording() {
  if (recording) return;
  clearTranscript();
  setStatus('Connecting…', 'busy');
  setBtnState('busy', 'Starting…');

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
    setStatus('Microphone permission denied.', 'error');
    setBtnState('idle', 'Start recording');
    return;
  }

  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  if (audioCtx.state === 'suspended') {
    try { await audioCtx.resume(); } catch { /* best effort */ }
  }

  const source = audioCtx.createMediaStreamSource(mediaStream);

  analyser = audioCtx.createAnalyser();
  analyser.fftSize = 1024;
  analyser.smoothingTimeConstant = 0.6;
  source.connect(analyser);

  // ScriptProcessorNode is deprecated but universally supported; AudioWorklet
  // would be the production-correct path (off-main-thread, lower jitter).
  // For a 3-second-chunk demo, the simpler API saves a worklet module load.
  processorNode = audioCtx.createScriptProcessor(4096, 1, 1);
  source.connect(processorNode);
  // Connect to a muted gain so the processor actually runs without playing back.
  const muted = audioCtx.createGain();
  muted.gain.value = 0;
  processorNode.connect(muted);
  muted.connect(audioCtx.destination);

  pendingChunks = [];
  pendingSamples = 0;
  inflight = Promise.resolve();
  inflightCount = 0;

  processorNode.onaudioprocess = (event) => {
    if (!recording) return;
    const input = event.inputBuffer.getChannelData(0);
    const ds = downsampleTo16k(input, audioCtx.sampleRate);
    // Copy because the underlying ArrayBuffer is reused by AudioContext.
    pendingChunks.push(new Float32Array(ds));
    pendingSamples += ds.length;
    if (pendingSamples >= SEGMENT_SAMPLES) flushPending(false);
  };

  recording = true;
  sessionStart = Date.now();
  setStatus('Listening - speak now', 'live');
  setBtnState('recording', 'Stop');
  startViz();
  timerInterval = setInterval(updateTimer, 250);
  updateTimer();
}

function flushPending(isFinal) {
  if (pendingSamples === 0) return;
  const merged = new Float32Array(pendingSamples);
  let off = 0;
  for (const c of pendingChunks) {
    merged.set(c, off);
    off += c.length;
  }
  pendingChunks = [];
  pendingSamples = 0;
  // Skip a too-short tail (<300 ms) on session end - Whisper hallucinates badly on it.
  if (isFinal && merged.length < TARGET_SAMPLE_RATE * 0.3) return;
  postChunk(encodeWav(merged));
}

function stopRecording(reason) {
  if (!recording) return;
  recording = false;

  if (timerInterval) { clearInterval(timerInterval); timerInterval = null; }

  // Flush whatever's pending so we don't drop the user's last words.
  try { flushPending(true); } catch { /* ignore */ }

  // Wait for inflight POSTs to finish before declaring done.
  const finalize = () => {
    if (reason) setStatus(reason, 'error');
    else if (statusEl.dataset.state !== 'error') setStatus('Idle');
    setBtnState('idle', 'Start recording');
    stopViz();
    partialEl.textContent = '';
  };
  inflight.finally(finalize);

  if (processorNode) { try { processorNode.disconnect(); } catch { } processorNode = null; }
  if (analyser) { try { analyser.disconnect(); } catch { } analyser = null; }
  if (mediaStream) {
    mediaStream.getTracks().forEach((t) => t.stop());
    mediaStream = null;
  }
  if (audioCtx) {
    audioCtx.close().catch(() => { /* already closed */ });
    audioCtx = null;
  }
}

// ---------- Events ----------

btn.addEventListener('click', () => {
  if (recording) stopRecording();
  else startRecording();
});

window.addEventListener('beforeunload', () => {
  if (recording) stopRecording();
});

// Warm up the Lambda before the user clicks (cuts the cold start hit).
fetch('/api/health').catch(() => { /* warm-up failing isn't fatal */ });
