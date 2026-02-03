# app/streaming/server.py
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from .buffer import AudioBuffer
from .engine import StreamingEngine
from faster_whisper import WhisperModel
import os
import librosa
import asyncio

app = FastAPI()

print("🔄 Loading fine-tuned Hinglish model...")

MODEL_PATH = os.path.abspath("whisper-hinglish-ct2")
GLOBAL_MODEL = WhisperModel(
    MODEL_PATH,
    device="cuda",
    compute_type="int8"
)

if hasattr(GLOBAL_MODEL.feature_extractor, "mel_filters") and GLOBAL_MODEL.feature_extractor.mel_filters.shape[0] == 80:
    print("[Streaming] ⚠️ Patching to 128 mels for V3 model")
    GLOBAL_MODEL.feature_extractor.mel_filters = librosa.filters.mel(sr=16000, n_fft=400, n_mels=128)
    GLOBAL_MODEL.feature_extractor.n_mels = 128

print("✅ Model loaded")

@app.websocket("/ws/live")
async def live(ws: WebSocket):
    await ws.accept()

    buffer = AudioBuffer()
    engine = StreamingEngine(model=GLOBAL_MODEL)
    
    is_processing = False
    last_result = {
        "status": "ok",
        "buffer_seconds": 0.0,
        "committed": "",
        "unstable": ""
    }

    try:
        while True:
            audio = await ws.receive_bytes()
            buffer.add(audio)

            buffer_sec = len(buffer.get()) / 16000

            # ✅ SAFER BUFFER CAP
            if buffer_sec > 15.0:
                buffer.trim(buffer_sec - 10.0)
                buffer_sec = len(buffer.get()) / 16000

            # Minimum gate
            if buffer_sec < 2.5:
                await ws.send_json({
                    "status": "ok",
                    "buffer_seconds": round(buffer_sec, 2),
                    "committed": "",
                    "unstable": ""
                })
                continue

            # Skip if processing
            if is_processing:
                await ws.send_json(last_result)
                continue

            is_processing = True
            
            try:
                # Run in executor
                loop = asyncio.get_event_loop()
                result = await loop.run_in_executor(
                    None, 
                    engine.process, 
                    buffer.get()
                )
                
                # ✅ CONSERVATIVE TRIMMING - Only trim if we got commits
                if result.get("committed"):
                    cut_time = result.get("cut_time", 0.0)
                    if cut_time > 3.5:
                        buffer.trim(cut_time - 3.5)

                last_result = {
                    "status": "ok",
                    "buffer_seconds": round(len(buffer.get()) / 16000, 2),
                    "committed": result["committed"],
                    "unstable": result["unstable"]
                }
                
                await ws.send_json(last_result)
                
            except Exception as e:
                print(f"❌ Processing error: {e}")
                import traceback
                traceback.print_exc()
                # Send error response but keep connection alive
                await ws.send_json({
                    "status": "error",
                    "buffer_seconds": buffer_sec,
                    "committed": "",
                    "unstable": "[processing error]"
                })
            finally:
                is_processing = False

    except WebSocketDisconnect:
        print("Client disconnected")
    except Exception as e:
        print(f"❌ WebSocket error: {e}")
        import traceback
        traceback.print_exc()