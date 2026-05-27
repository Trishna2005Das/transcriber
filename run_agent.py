"""
Voice AI Sales Agent - Orchestrator
Connects ASR (port 8000) → Gemini LLM → TTS (port 8001)
"""
import asyncio
import json
import io
import sys
import os
import signal
import queue
import numpy as np
import sounddevice as sd
import soundfile as sf
import requests
import websockets
import time

# Add project root to path
sys.path.insert(0, os.path.dirname(__file__))

from app.db import init_db, create_session, get_session, update_session
from app.gemini_brain import generate_reply

# --- Configuration ---
ASR_WS_URL = os.environ.get("ASR_WS_URL", "ws://localhost:8000/ws/live")
TTS_HTTP_URL = os.environ.get("TTS_HTTP_URL", "http://localhost:8001/speak")
TRANSCRIBER_API_KEY = os.environ.get("TRANSCRIBER_API_KEY")  # bearer for ASR + TTS
SILENCE_TIMEOUT = 1.5  # seconds of silence before processing

# --- Audio Capture Config ---
SAMPLE_RATE = 16000          # Must match server expectation
CHUNK_DURATION_MS = 100      # 100ms chunks
CHUNK_SIZE = int(SAMPLE_RATE * CHUNK_DURATION_MS / 1000)
CHANNELS = 1

audio_queue: queue.Queue = queue.Queue()

def audio_callback(indata, frames, time_info, status):
    """Called by sounddevice for every chunk of mic audio."""
    if status:
        pass
    audio_queue.put(indata[:, 0].copy())


TTS_REQUEST_TIMEOUT = float(os.environ.get("TTS_REQUEST_TIMEOUT", "15"))


async def text_to_speech(text: str):
    """Retrieve TTS audio and return (data, samplerate). Both are None on failure."""
    if not text or not text.strip():
        return None, None
    try:
        loop = asyncio.get_event_loop()

        def fetch():
            headers = {}
            if TRANSCRIBER_API_KEY:
                headers["Authorization"] = f"Bearer {TRANSCRIBER_API_KEY}"
            response = requests.post(
                TTS_HTTP_URL,
                json={"text": text},
                timeout=TTS_REQUEST_TIMEOUT,
                headers=headers,
            )
            response.raise_for_status()
            audio_data = io.BytesIO(response.content)
            return sf.read(audio_data)

        return await loop.run_in_executor(None, fetch)
    except Exception as e:
        print(f"  ⚠️  TTS Error: {e}")
        return None, None


async def run_agent():
    init_db()
    session_id = create_session()
    conversation = []

    print("=" * 60)
    print("  🎙️  Voice AI Sales Agent")
    print("=" * 60)
    print(f"  Session: {session_id}")
    print(f"  ASR: {ASR_WS_URL}")
    print(f"  TTS: {TTS_HTTP_URL}")
    print("  Speak into your microphone. Press Ctrl+C to quit.")
    print("=" * 60)

    # Play greeting
    greeting = "Hey there! I'm your TranscribePro assistant. What can I help you with today?"
    print(f"\n  🤖 Agent: {greeting}")
    conversation.append({"role": "assistant", "content": greeting})
    update_session(session_id, conversation)
    
    greeting_data, greeting_sr = await text_to_speech(greeting)
    if greeting_data is not None:
        sd.play(greeting_data, samplerate=greeting_sr)
        # Non-blocking wait based on audio duration
        await asyncio.sleep(len(greeting_data) / greeting_sr)

    # Connect to ASR WebSocket — token passed via `bearer.<token>` subprotocol
    # so it never appears in URL/access logs.
    subprotocols = [f"bearer.{TRANSCRIBER_API_KEY}"] if TRANSCRIBER_API_KEY else None
    try:
        async with websockets.connect(
            ASR_WS_URL,
            ping_interval=20,
            ping_timeout=30,
            subprotocols=subprotocols,
        ) as ws:
            print("\n  ✅ Connected to ASR server!")
            print("  🎤 Listening... (speak now)\n")

            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="float32",
                blocksize=CHUNK_SIZE,
                callback=audio_callback,
            )
            stream.start()

            async def sender_task():
                while True:
                    try:
                        chunk = audio_queue.get_nowait()
                        await ws.send(chunk.astype(np.float32).tobytes())
                    except queue.Empty:
                        await asyncio.sleep(0.01)
                    except websockets.exceptions.ConnectionClosed:
                        break

            sender = asyncio.create_task(sender_task())

            utterance = ""
            last_audio_time = time.monotonic()
            processing = False
            tts_task = None
            playback_end_time = 0.0

            while True:
                try:
                    message = await asyncio.wait_for(ws.recv(), timeout=60)
                    data = json.loads(message)

                    committed = data.get("committed", "")
                    unstable = data.get("unstable", "")

                    now = time.monotonic()

                    # If we heard ANY speech (committed or unstable)
                    if committed or unstable:
                        last_audio_time = now

                        # --- INTERRUPTION LOGIC ---
                        # If TTS was currently playing, stop it immediately!
                        if now < playback_end_time or processing:
                            try:
                                sd.stop()
                            except Exception as e:
                                print(f"  ⚠️ sd.stop failed: {e}")
                            playback_end_time = 0.0
                            if tts_task and not tts_task.done():
                                tts_task.cancel()

                            # Only print interrupt if we were actually processing/speaking
                            if processing:
                                print("\n  🛑 Interrupted by your voice!")
                                print("\n  🎤 Listening...")

                            processing = False

                    # Append confirmed words to our buffer
                    if committed:
                        utterance = (utterance + " " + committed).strip()

                    # Display Live UI update
                    display = utterance
                    if unstable:
                        display += f" \033[90m[{unstable}]\033[0m"

                    if display:
                        print(f"\r\033[2K  📝 {display}", end="", flush=True)

                    # --- TRIGGER LLM ON SILENCE ---
                    # If we have spoken words, and enough time has passed, send to Gemini!
                    if utterance and not processing and now >= playback_end_time:
                        if now - last_audio_time > SILENCE_TIMEOUT:
                            processing = True
                            final_text = utterance
                            utterance = ""

                            print(f"\r\033[2K  👤 You: {final_text}")

                            conversation.append({"role": "user", "content": final_text})
                            update_session(session_id, conversation)

                            print("  🧠 Thinking...")

                            async def handle_reply():
                                # `nonlocal` so the finally block can guarantee the
                                # agent never gets stuck in `processing=True` no
                                # matter what fails inside.
                                nonlocal processing, playback_end_time, last_audio_time
                                played = False
                                try:
                                    loop = asyncio.get_event_loop()
                                    reply = await loop.run_in_executor(
                                        None, generate_reply, conversation
                                    )
                                    if not reply or not str(reply).strip():
                                        print("  ⚠️ Gemini returned empty reply; skipping turn")
                                        return
                                    print(f"  🤖 Agent: {reply}")

                                    conversation.append({"role": "assistant", "content": reply})
                                    update_session(session_id, conversation)

                                    audio_data, sr = await text_to_speech(reply)
                                    if audio_data is None or sr is None or len(audio_data) == 0:
                                        print("  ⚠️ TTS returned empty audio; skipping playback")
                                        return
                                    sd.play(audio_data, samplerate=sr)
                                    playback_end_time = time.monotonic() + (len(audio_data) / sr)
                                    played = True
                                except asyncio.CancelledError:
                                    # Interrupt path is normal; let it bubble up
                                    # so the task ends in a CANCELLED state.
                                    raise
                                except Exception as e:
                                    print(f"  ⚠️ Error handling reply: {e}")
                                finally:
                                    processing = False
                                    last_audio_time = time.monotonic()
                                    if not played:
                                        # Make sure we don't gate the next turn on a
                                        # stale playback_end_time from a prior reply.
                                        playback_end_time = time.monotonic()
                                    print("\n  🎤 Listening...\n")

                            tts_task = asyncio.create_task(handle_reply())

                except asyncio.TimeoutError:
                    try:
                        await ws.ping()
                    except Exception:
                        break
            
            # Clean up properly if we break the loop
            sender.cancel()
            stream.stop()
            stream.close()

    except websockets.exceptions.ConnectionClosedError:
        print("\n  ❌ ASR connection closed.")
    except ConnectionRefusedError:
        print(f"\n  ❌ Cannot connect to ASR server at {ASR_WS_URL}")
        print("  Make sure the ASR server is running!")
    except KeyboardInterrupt:
        print("\n\n  👋 Session ended. Goodbye!")


if __name__ == "__main__":
    try:
        asyncio.run(run_agent())
    except KeyboardInterrupt:
        print("\n  Bye!")
