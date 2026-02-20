# mic_client.py - CLI Microphone Streaming Client
# Captures live audio from your microphone and streams it to the ASR server
# Usage: python mic_client.py
# Press Ctrl+C to stop

import asyncio
import queue
import json
import re
import sys

import sounddevice as sd
import websockets
import numpy as np

# ── Config ───────────────────────────────────────────────────────────
SAMPLE_RATE = 16000          # Must match server expectation
CHUNK_DURATION_MS = 100      # 100ms chunks → 1600 samples
CHUNK_SIZE = int(SAMPLE_RATE * CHUNK_DURATION_MS / 1000)
SERVER_URI = "ws://localhost:8000/ws/live"
CHANNELS = 1

# Thread-safe queue: sounddevice callback → async loop
audio_queue: queue.Queue = queue.Queue()


def audio_callback(indata, frames, time_info, status):
    """Called by sounddevice for every chunk of mic audio."""
    if status:
        print(f"\n⚠️  Audio status: {status}", file=sys.stderr)
    # indata is (frames, channels) float32 → flatten to 1-D
    audio_queue.put(indata[:, 0].copy())


async def stream_mic():
    """Capture mic audio and stream to the ASR WebSocket server."""
    full_transcript = ""
    last_unstable = ""

    print("=" * 55)
    print("🎙️  Real-Time Hinglish Transcriber")
    print("=" * 55)
    print(f"📡 Connecting to {SERVER_URI} ...")

    try:
        async with websockets.connect(
            SERVER_URI, ping_interval=20, ping_timeout=30
        ) as ws:
            print("✅ Connected! Speak into your microphone...")
            print("   Press Ctrl+C to stop.\n")

            # Start the mic stream (runs in a separate thread via PortAudio)
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype="float32",
                blocksize=CHUNK_SIZE,
                callback=audio_callback,
            )
            stream.start()

            try:
                while True:
                    # Pull the next chunk from the queue (blocking with timeout)
                    try:
                        chunk = audio_queue.get(timeout=0.2)
                    except queue.Empty:
                        continue

                    # Send raw float32 bytes to the server
                    await ws.send(chunk.astype(np.float32).tobytes())

                    # Receive the transcription result
                    msg = await ws.recv()
                    data = json.loads(msg)

                    # Accumulate committed words
                    committed = data.get("committed", "")
                    if committed:
                        full_transcript = (full_transcript + " " + committed).strip()

                    last_unstable = data.get("unstable", "")

                    # Display: committed text + unstable preview
                    display = full_transcript
                    if last_unstable:
                        display += f"  \033[90m[{last_unstable}]\033[0m"

                    # Overwrite the current line for a live feel
                    print(f"\r\033[K{display}", end="", flush=True)

            except KeyboardInterrupt:
                pass
            finally:
                stream.stop()
                stream.close()

    except ConnectionRefusedError:
        print(
            "\n❌ Could not connect to the server.\n"
            "   Make sure the server is running:\n"
            "   uvicorn app.streaming.server:app --host 0.0.0.0 --port 8000"
        )
        return

    # ── Final output ─────────────────────────────────────────────────
    if last_unstable:
        full_transcript = (full_transcript + " " + last_unstable).strip()

    final_clean = re.sub(r"\s+", " ", full_transcript).strip()

    print("\n")
    print("=" * 55)
    print("📝 FINAL TRANSCRIPT:")
    print(final_clean)
    print("=" * 55)


if __name__ == "__main__":
    try:
        asyncio.run(stream_mic())
    except KeyboardInterrupt:
        pass
