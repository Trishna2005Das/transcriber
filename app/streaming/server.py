# app/streaming/server.py
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from .buffer import AudioBuffer
from .engine import StreamingEngine
from faster_whisper import WhisperModel
import os

app = FastAPI()

# 🔒 STEP 2: GLOBAL MODEL (LOAD ONCE)
print("🔄 Loading ASR model...")

# Use absolute path if needed, or relative if CWD is correct. 
# Assuming 'whisper-hinglish-ct2' is in the root where we run uvicorn.
model_path = "whisper-hinglish-ct2" 
if not os.path.exists(model_path):
    pass

GLOBAL_MODEL = WhisperModel(
    model_path,   
    device="cuda",
    compute_type="int8"
)
print("✅ ASR model loaded")

@app.websocket("/ws/live")
async def live(ws: WebSocket):
    await ws.accept()

    # Per-user state
    buffer = AudioBuffer()
    engine = StreamingEngine(model=GLOBAL_MODEL)  # ← NEW

    try:
        while True:
            audio = await ws.receive_bytes()
            buffer.add(audio)

            # Step 3: Call engine (but no ASR yet)
            result, _ = engine.process(buffer.get())

            # Step 3: still dummy response but with engine_alive flag
            await ws.send_json({
                "status": "ok",
                "buffer_seconds": round(len(buffer.get()) / 16000, 2),
                "engine_alive": True,
                "transcription": result
            })


    except WebSocketDisconnect:
        print("Client disconnected")
