# app/streaming/server.py
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from .buffer import AudioBuffer
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))
from app.asr.model import transcribe as batch_transcribe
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
    
    # Track what we've already sent as a finalized string
    committed_transcript = ""
    # Keep track of how many words in the current best transcription have been committed
    committed_word_count = 0
    # Delay: only commit words that are this many positions behind the end
    STABILITY_MARGIN = 3
    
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
                
                # Clean and normalize
                full_clean = re.sub(r'[.,!?;:\'\"(){}\[\]]', '', full_text)
                full_clean = re.sub(r'\s+', ' ', full_clean.lower()).strip()
                cur_words = full_clean.split() if full_clean else []
                
                # Only commit words that are "stable" (STABILITY_MARGIN words behind the end)
                stable_count = max(0, len(cur_words) - STABILITY_MARGIN)
                
                new_words = []
                if stable_count > committed_word_count:
                    # Get the new stable words to commit
                    new_words = cur_words[committed_word_count:stable_count]
                    committed_word_count = stable_count
                
                # The unstable part (last STABILITY_MARGIN words)
                unstable_words = cur_words[stable_count:] if cur_words else []
                
                # Trim buffer if > 30s
                if buffer_sec > 30.0:
                    buffer.trim(buffer_sec - 20.0)
                    # After trim, reset tracking but keep what we've committed
                    # The new audio context may produce different words
                    committed_word_count = 0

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