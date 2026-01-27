# app/streaming/server.py
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from .buffer import AudioBuffer
from .engine import StreamingEngine
from faster_whisper import WhisperModel

app = FastAPI()

# 🔒 STEP 2: GLOBAL MODEL (LOAD ONCE)
print("🔄 Loading ASR model (medium, float16)...")

GLOBAL_MODEL = WhisperModel(
    "medium",
    device="cuda",
    compute_type="float16"
)

print("✅ ASR model loaded")


@app.websocket("/ws/live")
async def live(ws: WebSocket):
    await ws.accept()

    # Per-user state
    buffer = AudioBuffer()
    engine = StreamingEngine(model=GLOBAL_MODEL)

    try:
        while True:
            audio = await ws.receive_bytes()
            buffer.add(audio)

            buffer_sec = len(buffer.get()) / 16000

            # 🛑 HARD BUFFER CAP (TEMP SAFETY)
            # Never allow Whisper to see >12s audio at this stage
            if buffer_sec > 12.0:
                # Trim oldest audio, keep last ~8 seconds
                buffer.trim(buffer_sec - 8.0)
                buffer_sec = len(buffer.get()) / 16000

            # 🔒 MINIMUM CONTEXT GATE
            if buffer_sec < 1.5:
                await ws.send_json({
                    "status": "ok",
                    "buffer_seconds": round(buffer_sec, 2),
                    "engine_alive": True,
                    "committed": "",
                    "unstable": ""
                })
                continue

            # ✅ SAFE ASR CALL
            result, _ = engine.process(buffer.get())

            # ✂️ AUDIO CUT (Phase-2 Step-6)
            cut_time = result.get("cut_time", 0.0)

            if cut_time > 0.0:
                buffer.trim(cut_time)
                # engine.total_committed = 0   # ❌ REMOVED commit cursor reset

            response = {
                "status": "ok",
                "buffer_seconds": round(len(buffer.get()) / 16000, 2),
                "engine_alive": True,
                "committed": result["committed"],
                "unstable": result["unstable"]
            }

            await ws.send_json(response)

    except WebSocketDisconnect:
        print("Client disconnected")
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"❌ Server Error: {e}")
