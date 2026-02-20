# app/streaming/server.py
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from .buffer import AudioBuffer
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))
from app.asr.model import transcribe as batch_transcribe
from app.asr.fuzzy_normalizer import normalize_text
from faster_whisper import WhisperModel
import librosa
import asyncio
import re

app = FastAPI()

print("🔄 Loading fine-tuned Hinglish model...")
MODEL_PATH = os.path.abspath("whisper-hinglish-ct2")
GLOBAL_MODEL = WhisperModel(MODEL_PATH, device="cuda", compute_type="int8")

if hasattr(GLOBAL_MODEL.feature_extractor, "mel_filters") and GLOBAL_MODEL.feature_extractor.mel_filters.shape[0] == 80:
    print("[Streaming] ⚠️ Patching to 128 mels for V3 model")
    GLOBAL_MODEL.feature_extractor.mel_filters = librosa.filters.mel(sr=16000, n_fft=400, n_mels=128)
    GLOBAL_MODEL.feature_extractor.n_mels = 128

print("✅ Model loaded")

@app.websocket("/ws/live")
async def live(ws: WebSocket):
    await ws.accept()
    buffer = AudioBuffer()
    
    # Keep track of how many words in the current best transcription have been committed
    committed_word_count = 0
    # Delay: only commit words that are this many positions behind the end
    STABILITY_MARGIN = 3
    # Max consecutive identical words allowed (caps Whisper hallucination loops)
    MAX_REPEAT = 2
    # Max buffer length before trim (shorter = fewer hallucinations)
    MAX_BUFFER_SEC = 15.0
    TRIM_TO_SEC = 10.0
    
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
        for phrase_len in range(8, 2, -1):  # try longest phrases first
            i = 0
            out = []
            while i < len(words):
                phrase = words[i:i + phrase_len]
                # Check if this phrase repeats immediately after
                if (len(phrase) == phrase_len
                        and i + phrase_len * 2 <= len(words)
                        and words[i + phrase_len:i + phrase_len * 2] == phrase):
                    # Skip all consecutive repeats, keep only 1
                    j = i + phrase_len
                    while j + phrase_len <= len(words) and words[j:j + phrase_len] == phrase:
                        j += phrase_len
                    out.extend(phrase)  # keep one occurrence
                    i = j
                else:
                    out.append(words[i])
                    i += 1
            words = out
        return words
    
    def _clean(words):
        """Apply all dedup stages."""
        return _dedup_phrases(_dedup_words(words))
    
    try:
        while True:
            audio = await ws.receive_bytes()
            buffer.add(audio)
            buffer_sec = len(buffer.get()) / 16000

            if buffer_sec < 3.0:
                await ws.send_json({
                    "status": "ok",
                    "buffer_seconds": round(buffer_sec, 2),
                    "committed": "",
                    "unstable": ""
                })
                continue

            try:
                # Batch decode the entire buffer
                loop = asyncio.get_event_loop()
                full_text = await loop.run_in_executor(
                    None,
                    batch_transcribe,
                    buffer.get()
                )
                
                # Clean and normalize using fuzzy normalizer
                full_clean = normalize_text(full_text)
                raw_words = full_clean.split() if full_clean else []
                
                # ── Dedup: single-word repeats + phrase repeats ──────────
                cur_words = _clean(raw_words)
                
                # Only commit words that are "stable" (STABILITY_MARGIN words behind the end)
                stable_count = max(0, len(cur_words) - STABILITY_MARGIN)
                
                new_words = []
                if stable_count > committed_word_count:
                    # Get the new stable words to commit
                    new_words = cur_words[committed_word_count:stable_count]
                    committed_word_count = stable_count
                
                # The unstable part (last STABILITY_MARGIN words)
                unstable_words = cur_words[stable_count:] if cur_words else []
                
                # ── Trim buffer if too long ──────────────────────────────
                if buffer_sec > MAX_BUFFER_SEC:
                    buffer.trim(buffer_sec - TRIM_TO_SEC)
                    # Re-transcribe trimmed buffer and recalibrate word count
                    # so already-spoken words aren't re-committed
                    recal_text = await loop.run_in_executor(
                        None, batch_transcribe, buffer.get()
                    )
                    recal_clean = normalize_text(recal_text)
                    recal_words = _clean(recal_clean.split() if recal_clean else [])
                    committed_word_count = len(recal_words)

                await ws.send_json({
                    "status": "ok",
                    "buffer_seconds": round(buffer_sec, 2),
                    "committed": " ".join(new_words) if new_words else "",
                    "unstable": " ".join(unstable_words) if unstable_words else ""
                })
                
            except Exception as e:
                print(f"❌ Error: {e}")
                import traceback
                traceback.print_exc()

    except WebSocketDisconnect:
        print("Client disconnected")