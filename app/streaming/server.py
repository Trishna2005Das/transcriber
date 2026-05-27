# app/streaming/server.py
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from .buffer import AudioBuffer
from .silence_gate import SilenceGate
import sys
import os
import time
import uuid
sys.path.append(os.path.dirname(os.path.dirname(__file__)))
from app.asr.model import transcribe as batch_transcribe
from app.asr.fuzzy_normalizer import normalize_text
from app.auth import authenticate_websocket, get_bucket, init_auth_db
from app.logging_config import bind, clear, configure_logging, get_logger
from app.metrics import (
    asr_hallucinations_skipped_total,
    asr_rate_limited_total,
    asr_session_closed_total,
    asr_session_started_total,
    asr_transcription_latency_ms,
    attach_metrics_endpoint,
)
from app.tracing import setup_tracing
from faster_whisper import WhisperModel
import librosa
import asyncio

configure_logging()
log = get_logger(__name__)
init_auth_db()

# Limits / rate config (per key, overridable via env).
MAX_SESSION_SECONDS = float(os.environ.get("ASR_MAX_SESSION_SECONDS", "600"))  # 10 min
MAX_CONCURRENT_PER_KEY = int(os.environ.get("ASR_MAX_CONCURRENT_PER_KEY", "3"))
INBOUND_FRAME_BURST = int(os.environ.get("ASR_FRAME_BURST", "200"))           # burst frames
INBOUND_FRAME_PER_SEC = float(os.environ.get("ASR_FRAMES_PER_SEC", "20.0"))  # 20 frames/s sustained
_ASR_BUCKETS = get_bucket("asr.frames", INBOUND_FRAME_BURST, INBOUND_FRAME_PER_SEC)
_ACTIVE_SESSIONS: dict[str, int] = {}

app = FastAPI()
attach_metrics_endpoint(app)
setup_tracing("transcriber-asr", app)

MODEL_PATH = os.path.abspath(os.environ.get("WHISPER_MODEL_DIR", "whisper-hinglish-ct2"))
if not os.path.isdir(MODEL_PATH):
    raise FileNotFoundError(
        f"Whisper model directory not found at {MODEL_PATH!r}. "
        "Run `make download-model` to fetch the weights."
    )
DEVICE = os.environ.get("ASR_DEVICE", "cuda")
COMPUTE_TYPE = os.environ.get("ASR_COMPUTE_TYPE", "int8")
log.info("streaming_model_loading", path=MODEL_PATH, device=DEVICE, compute_type=COMPUTE_TYPE)
GLOBAL_MODEL = WhisperModel(MODEL_PATH, device=DEVICE, compute_type=COMPUTE_TYPE)

if hasattr(GLOBAL_MODEL.feature_extractor, "mel_filters") and GLOBAL_MODEL.feature_extractor.mel_filters.shape[0] == 80:
    log.warning("mel_filter_mismatch_patched", from_mels=80, to_mels=128)
    GLOBAL_MODEL.feature_extractor.mel_filters = librosa.filters.mel(sr=16000, n_fft=400, n_mels=128)
    GLOBAL_MODEL.feature_extractor.n_mels = 128

log.info("streaming_model_loaded", path=MODEL_PATH)

@app.websocket("/ws/live")
async def live(ws: WebSocket):
    session_id = uuid.uuid4().hex[:12]
    bind(session_id=session_id)
    api_key = await authenticate_websocket(ws, scope="asr")
    if api_key is None:
        clear()
        return

    # Cap concurrent sessions per key.
    active = _ACTIVE_SESSIONS.get(api_key.key_id, 0)
    if active >= MAX_CONCURRENT_PER_KEY:
        log.warning(
            "ws_session_rejected_concurrent_limit",
            key_id=api_key.key_id,
            active=active,
            limit=MAX_CONCURRENT_PER_KEY,
        )
        await ws.close(code=4429, reason="concurrent session limit")
        clear()
        return
    _ACTIVE_SESSIONS[api_key.key_id] = active + 1
    bind(key_id=api_key.key_id)

    session_start = time.monotonic()
    log.info(
        "ws_session_started",
        peer=str(ws.client) if ws.client else None,
        key_id=api_key.key_id,
    )
    asr_session_started_total.labels(key_id=api_key.key_id).inc()
    close_reason = "client_disconnect"
    buffer = AudioBuffer()
    
    # ── Prefix Consistency Decoding state ────────────────────────
    committed_word_count = 0          # how many words already sent to client
    prev_hypothesis: list[str] = []   # full word list from the PREVIOUS decode
    silence_frames = 0                # consecutive silent audio frames
    stale_decodes = 0                 # decodes since last commit (for forced update)
    
    # ── Tuning constants ─────────────────────────────────────────
    MAX_REPEAT = 2                    # max consecutive identical words
    MAX_BUFFER_SEC = 15.0             # trim buffer beyond this
    TRIM_TO_SEC = 10.0                # trim target
    MIN_BUFFER_SEC = 4.0              # minimum audio before first decode
    SAFETY_MARGIN = 1                 # keep N agreed words uncommitted as extra safety
    SILENCE_FRAMES_REQUIRED = 15      # ~1.5s of sustained silence before utterance reset
                                      # (at 100ms chunks = 15 frames)
    STALE_LIMIT = 10                  # force prev_hypothesis update after this many
                                      # stale (no-commit) decodes

    # Adaptive silence gate replaces a per-device-tuned `SILENCE_ENERGY`
    # magic constant. Calibrates on the first ~500 ms of audio.
    silence_gate = SilenceGate(
        sample_rate=16000,
        multiplier=float(os.environ.get("SILENCE_GATE_MULTIPLIER", "3.0")),
    )
    
    _PUNCT = str.maketrans('', '', '.,!?;:\'"()-')
    
    def _strip_punct(word: str) -> str:
        """Remove punctuation from a word for stable comparison."""
        return word.translate(_PUNCT)
    
    def _dedup_words(words):
        """Cap consecutive identical words to MAX_REPEAT."""
        out = []
        consec = 0
        prev = None
        for w in words:
            if w == prev:
                consec += 1
            else:
                consec = 1
                prev = w
            if consec <= MAX_REPEAT:
                out.append(w)
        return out
    
    def _dedup_phrases(words):
        """Collapse consecutively repeating multi-word phrases (3-8 word ngrams)."""
        for phrase_len in range(8, 2, -1):
            i = 0
            out = []
            while i < len(words):
                phrase = words[i:i + phrase_len]
                if (len(phrase) == phrase_len
                        and i + phrase_len * 2 <= len(words)
                        and words[i + phrase_len:i + phrase_len * 2] == phrase):
                    j = i + phrase_len
                    while j + phrase_len <= len(words) and words[j:j + phrase_len] == phrase:
                        j += phrase_len
                    out.extend(phrase)
                    i = j
                else:
                    out.append(words[i])
                    i += 1
            words = out
        return words
    
    def _clean(words):
        """Apply all dedup stages."""
        return _dedup_phrases(_dedup_words(words))

    def _common_prefix_len(a: list[str], b: list[str], start: int) -> int:
        """Return the index up to which lists a and b agree, starting from `start`.
        Comparison ignores punctuation so 'hai.' matches 'hai'."""
        i = start
        while i < len(a) and i < len(b) and _strip_punct(a[i]) == _strip_punct(b[i]):
            i += 1
        return i
    
    try:
        while True:
            # Hard session-duration cap.
            if time.monotonic() - session_start > MAX_SESSION_SECONDS:
                log.info("ws_session_duration_cap_reached", limit_sec=MAX_SESSION_SECONDS)
                await ws.close(code=4408, reason="session duration cap")
                close_reason = "duration_cap"
                break

            try:
                audio = await ws.receive_bytes()
            except WebSocketDisconnect:
                log.info("ws_client_disconnected")
                close_reason = "client_disconnect"
                break
            except Exception as e:
                log.warning("ws_receive_error", error=str(e), error_type=type(e).__name__)
                close_reason = "receive_error"
                break

            # Per-key inbound frame rate limit.
            if not _ASR_BUCKETS.take(api_key.key_id):
                log.warning("ws_inbound_rate_limited", key_id=api_key.key_id)
                asr_rate_limited_total.labels(key_id=api_key.key_id).inc()
                await ws.send_json({"status": "rate_limited"})
                continue

            buffer.add(audio)
            raw_audio = buffer.get()
            buffer_sec = len(raw_audio) / 16000

            # ── Wait for minimum audio ───────────────────────────
            if buffer_sec < MIN_BUFFER_SEC:
                await ws.send_json({
                    "status": "ok",
                    "buffer_seconds": round(buffer_sec, 2),
                    "committed": "",
                    "unstable": ""
                })
                continue

            # ── Silence gate: check last 0.5s of audio ───────────
            tail_samples = int(0.5 * 16000)
            tail = raw_audio[-tail_samples:] if len(raw_audio) >= tail_samples else raw_audio
            is_silent, energy, threshold = silence_gate.is_silence(tail)

            if is_silent:
                silence_frames += 1
                log.debug(
                    "silence_gate_below_threshold",
                    energy=round(energy, 6),
                    threshold=round(threshold, 6),
                    noise_floor=round(silence_gate.noise_floor or 0.0, 6),
                    silence_frames=silence_frames,
                )
                
                # Only reset after SUSTAINED silence (not brief pauses)
                if silence_frames >= SILENCE_FRAMES_REQUIRED:
                    # Finalize any remaining unstable words
                    if prev_hypothesis and len(prev_hypothesis) > committed_word_count:
                        final_words = prev_hypothesis[committed_word_count:]
                        normalized_final = normalize_text(" ".join(final_words))
                        await ws.send_json({
                            "status": "ok",
                            "buffer_seconds": round(buffer_sec, 2),
                            "committed": normalized_final,
                            "unstable": ""
                        })

                    # 🔥 Reset everything for new utterance
                    buffer.clear()
                    prev_hypothesis = []
                    committed_word_count = 0
                    silence_frames = 0
                    stale_decodes = 0
                
                # During silence buildup, just send status (no decode)
                await ws.send_json({
                    "status": "ok",
                    "buffer_seconds": round(buffer_sec, 2),
                    "committed": "",
                    "unstable": ""
                })
                continue
            else:
                # Speech detected — reset silence counter
                silence_frames = 0

            try:
                # ── Batch decode the entire buffer ───────────────
                loop = asyncio.get_event_loop()
                _decode_start = time.monotonic()
                full_text = await loop.run_in_executor(
                    None,
                    batch_transcribe,
                    raw_audio
                )
                asr_transcription_latency_ms.labels(key_id=api_key.key_id).observe(
                    (time.monotonic() - _decode_start) * 1000
                )

                log.debug("asr_raw_decode", text=full_text, buffer_sec=round(buffer_sec, 2))
                
                # ⚠️ Use RAW words for stability comparison
                # Normalization happens AFTER commit to avoid
                # corrupting prefix consistency (e.g. "how"→"ho")
                # Strip punctuation so 'hai.' and 'hai' are the same token
                raw_words = [_strip_punct(w) for w in full_text.lower().split()] if full_text else []
                raw_words = [w for w in raw_words if w]  # drop empty strings
                
                # Safety-net dedup (word + phrase level)
                cur_words = _clean(raw_words)
                
                # ── Hallucination filter ─────────────────────────
                # If the buffer has substantial audio but decode
                # produced very few words, it's a hallucination
                # (e.g. "Haan." on 8s of speech). Skip it entirely
                # without updating prev_hypothesis, so the next
                # real decode can still compare against the last
                # real one.
                min_expected = max(2, len(prev_hypothesis) // 3) if prev_hypothesis else 2
                if buffer_sec > 5.0 and len(cur_words) <= min_expected:
                    log.warning(
                        "asr_hallucination_skipped",
                        word_count=len(cur_words),
                        buffer_sec=round(buffer_sec, 2),
                        min_expected=min_expected,
                    )
                    asr_hallucinations_skipped_total.labels(key_id=api_key.key_id).inc()

                    # ── Trim buffer even during hallucination skips ──
                    # Otherwise buffer grows unbounded during long
                    # hallucination stretches (e.g. Busyakshakshakshan)
                    if buffer_sec > MAX_BUFFER_SEC:
                        buffer.trim(buffer_sec - TRIM_TO_SEC)
                        log.info(
                            "asr_buffer_trimmed_during_hallucination",
                            from_sec=round(buffer_sec, 2),
                            to_sec=TRIM_TO_SEC,
                        )
                    
                    await ws.send_json({
                        "status": "ok",
                        "buffer_seconds": round(buffer_sec, 2),
                        "committed": "",
                        "unstable": " ".join(cur_words) if cur_words else ""
                    })
                    continue
                
                # ── Prefix Consistency Decoding ──────────────────
                # Compare from committed_word_count onward — we only
                # validate NEW words for stability. Already-committed
                # words stay committed (can't un-send them). This avoids
                # the first-word oscillation problem where the model
                # flips between 'Hon'/'Haan'/'Haanashy' at position 0
                # and breaks all prefix agreement.
                
                if not prev_hypothesis:
                    # First decode — nothing to compare, everything is unstable
                    stable_count = committed_word_count
                else:
                    agreed_up_to = _common_prefix_len(
                        prev_hypothesis, cur_words, committed_word_count
                    )
                    # Keep SAFETY_MARGIN agreed words uncommitted for stability
                    stable_count = max(committed_word_count, agreed_up_to - SAFETY_MARGIN)
                
                new_words = []
                if stable_count > committed_word_count:
                    new_words = cur_words[committed_word_count:stable_count]
                    committed_word_count = stable_count
                
                # Unstable = everything from committed_word_count to end of cur_words
                unstable_words = cur_words[committed_word_count:] if cur_words else []
                
                # ── Update hypothesis for next comparison ────────
                # Only update prev_hypothesis when we made progress
                # (committed new words). This prevents shifted hypotheses
                # (e.g. 'honestly' insertion at position 1) from poisoning
                # the comparison. The next clean decode compares against
                # the last successful decode and can commit.
                if new_words:
                    prev_hypothesis = cur_words
                    stale_decodes = 0
                elif not prev_hypothesis:
                    prev_hypothesis = cur_words
                    stale_decodes = 0
                else:
                    stale_decodes += 1
                    if stale_decodes >= STALE_LIMIT:
                        # Force update to prevent permanent stall
                        prev_hypothesis = cur_words
                        stale_decodes = 0
                
                # ── Normalize ONLY committed words ───────────────
                # Apply fuzzy normalization after stability agreement,
                # so it never corrupts the prefix comparison.
                normalized_commit = normalize_text(" ".join(new_words)) if new_words else ""
                
                # ── Trim buffer if too long ──────────────────────
                if buffer_sec > MAX_BUFFER_SEC:
                    buffer.trim(buffer_sec - TRIM_TO_SEC)
                    recal_text = await loop.run_in_executor(
                        None, batch_transcribe, buffer.get()
                    )
                    recal_words = _clean(
                        [_strip_punct(w) for w in recal_text.lower().split()]
                        if recal_text else []
                    )
                    recal_words = [w for w in recal_words if w]
                    committed_word_count = len(recal_words)
                    prev_hypothesis = recal_words

                await ws.send_json({
                    "status": "ok",
                    "buffer_seconds": round(buffer_sec, 2),
                    "committed": normalized_commit,
                    "unstable": " ".join(unstable_words) if unstable_words else ""
                })
                
            except Exception as e:
                log.exception("asr_processing_error", error=str(e), error_type=type(e).__name__)

    except WebSocketDisconnect:
        log.info("ws_client_disconnected")
        close_reason = "client_disconnect"
    except Exception as e:
        log.exception("ws_unexpected_error", error=str(e), error_type=type(e).__name__)
        close_reason = "unexpected_error"
    finally:
        log.info(
            "ws_session_closed",
            duration_sec=round(time.monotonic() - session_start, 2),
            reason=close_reason,
        )
        asr_session_closed_total.labels(key_id=api_key.key_id, reason=close_reason).inc()
        # Decrement concurrent-session counter for the key.
        remaining = _ACTIVE_SESSIONS.get(api_key.key_id, 1) - 1
        if remaining <= 0:
            _ACTIVE_SESSIONS.pop(api_key.key_id, None)
        else:
            _ACTIVE_SESSIONS[api_key.key_id] = remaining
        clear()