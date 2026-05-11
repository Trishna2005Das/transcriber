# mic_client.py - CLI Microphone Streaming Client
# Captures live audio from your microphone and streams it to the ASR server
# Usage: python mic_client.py
# Press Ctrl+C to stop

import asyncio
import queue
import json
import re
import sys
import os

import sounddevice as sd
import websockets
import numpy as np
import colorama

colorama.init()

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
    prev_display_lines = 0   # track how many terminal lines last print used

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

                    # Clear previous multi-line display before reprinting
                    if prev_display_lines > 0:
                        # Move cursor up N lines and clear each one
                        sys.stdout.write(f"\033[{prev_display_lines}A")
                        for _ in range(prev_display_lines):
                            sys.stdout.write("\033[2K\n")
                        sys.stdout.write(f"\033[{prev_display_lines}A")

                    # Print and track how many terminal lines it occupies
                    try:
                        term_width = os.get_terminal_size().columns
                    except OSError:
                        term_width = 80
                    # +1 because even a partial line occupies one row
                    visible_len = len(display.replace("\033[90m", "").replace("\033[0m", ""))
                    prev_display_lines = max(1, (visible_len + term_width - 1) // term_width)
                    print(display, flush=True)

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
