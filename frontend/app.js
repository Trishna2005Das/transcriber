// app.js - capture mic, stream Float32 PCM to the Render-hosted
// WebSocket server, render transcripts word-by-word with a live audio
// visualiser. Backend lives at TRANSCRIBER_API_BASE (set in index.html).
//
// Architecture note (the one that bit us): Vercel Node serverless
// cannot hold long-lived WebSocket connections. The transcription
// server has therefore moved to Render free tier. Frontend stays on
// Vercel; cross-origin WS to Render is the live path.

const TARGET_SAMPLE_RATE = 16000;
const API_BASE = window.TRANSCRIBER_API_BASE || 'https://transcriber-api.onrender.com';
const WS_URL = API_BASE.replace(/^http/, 'ws') + '/api/ws';
const HEALTH_URL = API_BASE + '/api/health';
const SESSION_CAP_MS = 60_000;

// ---------- DOM ----------
const $ = (id) => document.getElementById(id);
const btn = $('recordBtn');
const btnLabel = btn.querySelector('.record-btn-label');
const timerEl = $('timer');
const timerCapEl = btn.parentElement?.querySelector('.timer-cap');
const statusEl = $('status');
const statusLabelEl = $('statusLabel');
const transcriptEl = $('transcript');
const transcriptCard = document.querySelector('.transcript-card');
const placeholder = $('placeholder');
const backendDot = $('backendDot');
const backendLabel = $('backendLabel');
const canvas = $('visualizer');

// ---------- Constants ----------
const STATE = Object.freeze({
  IDLE: 'idle',
  CONNECTING: 'connecting',
  RECORDING: 'recording',
  STOPPING: 'stopping',
  ERROR: 'error',
});

// ---------- Mutable state ----------
let state = STATE.IDLE;
let ws = null;
let audioCtx = null;
let analyserNode = null;
let mediaStream = null;
let processorNode = null;
let sessionStartedAt = 0;
let timerInterval = null;
let visualizerRAF = null;
let transcript = '';

// ============================================================================
// State machine - one place that maps state -> UI mutations.
// ============================================================================

function setState(next) {
  state = next;
  switch (next) {
    case STATE.IDLE:
      btn.setAttribute('aria-pressed', 'false');
      btn.disabled = false;
      btnLabel.textContent = 'Start recording';
      setStatus('Idle', 'idle');
      transcriptCard.classList.remove('live');
      timerEl.textContent = '0:00';
      if (timerEl.classList) {
        timerEl.classList.remove('warning', 'danger');
      }
      break;

    case STATE.CONNECTING:
      btn.disabled = true;
      btnLabel.textContent = 'Connecting';
      setStatus('Connecting', 'warning');
      break;

    case STATE.RECORDING:
      btn.disabled = false;
      btn.setAttribute('aria-pressed', 'true');
      btnLabel.textContent = 'Stop';
      setStatus('Live', 'live');
      transcriptCard.classList.add('live');
      break;

    case STATE.STOPPING:
      btn.disabled = true;
      btnLabel.textContent = 'Wrapping up';
      setStatus('Stopping', 'warning');
      break;

    case STATE.ERROR:
      btn.disabled = false;
      btn.setAttribute('aria-pressed', 'false');
      btnLabel.textContent = 'Try again';
      // statusEl text is already set by the caller of setState(ERROR)
      statusEl.dataset.state = 'error';
      transcriptCard.classList.remove('live');
      break;
  }
}

function setStatus(text, dataState) {
  statusLabelEl.textContent = text;
  statusEl.dataset.state = dataState;
}

function setBackendState(s) {
  backendDot.dataset.state = s;
  const labels = {
    checking: 'Connecting',
    warming: 'Warming up the model',
    ready: 'Backend ready',
    live: 'Live',
    failed: 'Backend offline',
  };
  backendLabel.textContent = labels[s] ?? s;
}

// ============================================================================
// Backend warm-up - aggressive because Render free sleeps after 15 min idle.
// Two-stage strategy:
//   1. Try one health ping with a 3 s ceiling. If it resolves, backend is warm.
//   2. Otherwise switch to "warming" UI and retry every 1.5 s for up to 60 s.
// Fires on page load, before the user touches anything.
// ============================================================================

async function ensureBackendWarm() {
  setBackendState('checking');
  const startedAt = performance.now();

  const tryOnce = (timeoutMs) =>
    new Promise((resolve, reject) => {
      const ctrl = new AbortController();
      const timer = setTimeout(() => ctrl.abort(), timeoutMs);
      fetch(HEALTH_URL, { signal: ctrl.signal, cache: 'no-store' })
        .then((r) => (r.ok ? resolve(true) : reject(new Error(`status ${r.status}`))))
        .catch(reject)
        .finally(() => clearTimeout(timer));
    });

  try {
    await tryOnce(3000);
    setBackendState('ready');
    return true;
  } catch {
    // fall through to slow path
  }

  setBackendState('warming');
  while (performance.now() - startedAt < 60_000) {
    try {
      await tryOnce(5000);
      setBackendState('ready');
      return true;
    } catch {
      await new Promise((r) => setTimeout(r, 1500));
    }
  }
  setBackendState('failed');
  return false;
}

// ============================================================================
// Audio plumbing
// ============================================================================

// Below this RMS we treat the chunk as room-tone silence and do NOT send
// it to the server. Without this gate, Whisper hallucinates familiar
// end-credit strings ("Please subscribe to my channel.") and repetitive
// nonsense ("hii hii hii hii") on silent segments. 0.005 is well below
// typical quiet-speech RMS (0.02-0.05) but well above mic room tone
// (0.0005-0.002) so quiet speech still gets through.
const SILENCE_RMS = 0.005;

function chunkRms(samples) {
  let sumSq = 0;
  for (let i = 0; i < samples.length; i++) sumSq += samples[i] * samples[i];
  return Math.sqrt(sumSq / samples.length);
}

// Linear-interpolation downsampler. Browser AudioContext usually emits
// 48 kHz; Whisper expects 16 kHz. Done on the client so we ship 1/3 the
// bytes per frame and the server stays stateless.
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

// ============================================================================
// Visualiser - canvas FFT bars in gold, tied to AnalyserNode.
// ============================================================================

function startVisualizer() {
  const ctx2d = canvas.getContext('2d');
  const dpr = window.devicePixelRatio || 1;

  const resize = () => {
    canvas.width = canvas.clientWidth * dpr;
    canvas.height = canvas.clientHeight * dpr;
  };
  resize();
  window.addEventListener('resize', resize);

  const bufLen = analyserNode.frequencyBinCount;
  const data = new Uint8Array(bufLen);

  const draw = () => {
    visualizerRAF = requestAnimationFrame(draw);
    if (!analyserNode) return;
    analyserNode.getByteFrequencyData(data);

    const w = canvas.width;
    const h = canvas.height;
    ctx2d.clearRect(0, 0, w, h);

    const barCount = 72;
    const step = Math.floor(bufLen / barCount);
    const barWidth = w / barCount;
    const centerY = h / 2;

    // Gold -> warm copper gradient, centred mirror bars.
    const grad = ctx2d.createLinearGradient(0, 0, w, 0);
    grad.addColorStop(0, 'rgba(212, 178, 117, 0.95)');
    grad.addColorStop(0.5, 'rgba(201, 169, 110, 0.95)');
    grad.addColorStop(1, 'rgba(168, 140, 82, 0.95)');
    ctx2d.fillStyle = grad;

    for (let i = 0; i < barCount; i++) {
      const v = data[i * step] / 255;
      const barHeight = Math.max(2 * dpr, v * h * 0.72);
      const x = i * barWidth + 1;
      const bw = Math.max(2, barWidth - 2);
      const y = centerY - barHeight / 2;
      // Rounded-rect bars where supported.
      if (ctx2d.roundRect) {
        const r = Math.min(bw / 2, barHeight / 2);
        ctx2d.beginPath();
        ctx2d.roundRect(x, y, bw, barHeight, r);
        ctx2d.fill();
      } else {
        ctx2d.fillRect(x, y, bw, barHeight);
      }
    }
  };
  draw();
}

function stopVisualizer() {
  if (visualizerRAF) {
    cancelAnimationFrame(visualizerRAF);
    visualizerRAF = null;
  }
  const ctx2d = canvas.getContext('2d');
  ctx2d?.clearRect(0, 0, canvas.width, canvas.height);
}

// ============================================================================
// Transcript rendering - word-by-word, animated.
// ============================================================================

let lastTranscriptLen = 0;

function renderTranscript(fullText) {
  // Append only the new tail. Re-rendering the full transcript every
  // 3 seconds would re-trigger every word's animation - glitchy.
  if (!fullText) return;
  const newTail = fullText.slice(lastTranscriptLen).trim();
  if (!newTail) return;
  lastTranscriptLen = fullText.length;

  transcriptCard.classList.add('has-content');
  if (placeholder) placeholder.style.opacity = '0';

  // Stagger by 28 ms per word so a 6-word chunk reads as a smooth wave.
  const words = newTail.split(/\s+/).filter(Boolean);
  words.forEach((w, i) => {
    const span = document.createElement('span');
    span.className = 'word';
    span.textContent = w;
    span.style.animationDelay = `${i * 28}ms`;
    transcriptEl.appendChild(span);
  });
}

function resetTranscript() {
  transcript = '';
  lastTranscriptLen = 0;
  transcriptEl.textContent = '';
  if (placeholder) placeholder.style.opacity = '';
  transcriptCard.classList.remove('has-content');
}

// ============================================================================
// Timer with colour shift.
// ============================================================================

function startTimer() {
  sessionStartedAt = performance.now();
  timerInterval = setInterval(() => {
    const elapsed = (performance.now() - sessionStartedAt) / 1000;
    const cap = SESSION_CAP_MS / 1000;
    const m = Math.floor(elapsed / 60);
    const s = Math.floor(elapsed % 60);
    timerEl.textContent = `${m}:${s.toString().padStart(2, '0')}`;
    timerEl.classList.remove('warning', 'danger');
    if (elapsed >= 55) timerEl.classList.add('danger');
    else if (elapsed >= 45) timerEl.classList.add('warning');
    if (elapsed >= cap) stopRecording();
  }, 200);
}

function stopTimer() {
  if (timerInterval) {
    clearInterval(timerInterval);
    timerInterval = null;
  }
}

// ============================================================================
// Recording lifecycle
// ============================================================================

async function startRecording() {
  if (state !== STATE.IDLE && state !== STATE.ERROR) return;
  setState(STATE.CONNECTING);
  resetTranscript();

  // Confirm the backend is awake before asking for mic permission - a
  // 30-second cold start with the mic indicator already lit feels weird.
  const warm = await ensureBackendWarm();
  if (!warm) {
    setStatus('Backend unavailable. Try again in a moment.', 'error');
    setState(STATE.ERROR);
    return;
  }

  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
  } catch {
    setStatus('Microphone permission denied.', 'error');
    setState(STATE.ERROR);
    return;
  }

  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  // Safari needs an explicit resume after creation, even inside a user gesture.
  if (audioCtx.state === 'suspended') {
    try { await audioCtx.resume(); } catch { /* best effort */ }
  }

  const source = audioCtx.createMediaStreamSource(mediaStream);

  analyserNode = audioCtx.createAnalyser();
  analyserNode.fftSize = 256;
  analyserNode.smoothingTimeConstant = 0.75;
  source.connect(analyserNode);

  processorNode = audioCtx.createScriptProcessor(4096, 1, 1);
  source.connect(processorNode);
  // ScriptProcessor needs to be connected to *something* for its callback
  // to fire. Route to a muted GainNode so we don't echo audio back.
  const sink = audioCtx.createGain();
  sink.gain.value = 0;
  processorNode.connect(sink);
  sink.connect(audioCtx.destination);

  ws = new WebSocket(WS_URL);
  ws.binaryType = 'arraybuffer';

  ws.addEventListener('open', () => {
    setState(STATE.RECORDING);
    setBackendState('live');
    startTimer();
    startVisualizer();
  });

  ws.addEventListener('message', (ev) => {
    let msg;
    try { msg = JSON.parse(ev.data); } catch { return; }

    if (msg.type === 'partial' || msg.type === 'final') {
      const full = msg.transcript ?? msg.text ?? '';
      transcript = full;
      renderTranscript(full);
    } else if (msg.type === 'error') {
      setStatus(msg.message || 'Server error', 'error');
      setState(STATE.ERROR);
      cleanup();
    }
  });

  ws.addEventListener('close', () => {
    if (state === STATE.RECORDING || state === STATE.STOPPING) {
      cleanup();
      if (state !== STATE.ERROR) setState(STATE.IDLE);
      setBackendState('ready');
    }
  });

  ws.addEventListener('error', () => {
    setStatus('Connection error.', 'error');
    setState(STATE.ERROR);
    cleanup();
  });

  processorNode.onaudioprocess = (event) => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    const input = event.inputBuffer.getChannelData(0);
    const downsampled = downsampleTo16k(input, audioCtx.sampleRate);
    // Silence gate - room-tone chunks never reach Whisper so it cannot
    // hallucinate "Please subscribe" / "hii hii hii" from them.
    if (chunkRms(downsampled) < SILENCE_RMS) return;
    try { ws.send(downsampled.buffer); } catch { /* socket may be closing */ }
  };
}

function stopRecording() {
  if (state !== STATE.RECORDING) return;
  setState(STATE.STOPPING);
  if (ws && ws.readyState === WebSocket.OPEN) {
    try { ws.send(JSON.stringify({ type: 'end' })); } catch {}
    setTimeout(() => {
      try { ws.close(); } catch {}
    }, 800);
  } else {
    cleanup();
    setState(STATE.IDLE);
  }
}

function cleanup() {
  stopTimer();
  stopVisualizer();
  if (processorNode) {
    try { processorNode.disconnect(); } catch {}
    processorNode = null;
  }
  if (analyserNode) {
    try { analyserNode.disconnect(); } catch {}
    analyserNode = null;
  }
  if (mediaStream) {
    mediaStream.getTracks().forEach((t) => t.stop());
    mediaStream = null;
  }
  if (audioCtx) {
    audioCtx.close().catch(() => {});
    audioCtx = null;
  }
  ws = null;
}

// ============================================================================
// Wire-up
// ============================================================================

btn.addEventListener('click', () => {
  if (state === STATE.RECORDING) stopRecording();
  else if (state === STATE.IDLE || state === STATE.ERROR) startRecording();
});

window.addEventListener('beforeunload', () => {
  if (ws && ws.readyState === WebSocket.OPEN) {
    try { ws.send(JSON.stringify({ type: 'end' })); } catch {}
    try { ws.close(); } catch {}
  }
  cleanup();
});

// Kick off as early as possible so the Render lambda is awake by the
// time the user reaches for the mic button.
ensureBackendWarm();
setState(STATE.IDLE);
