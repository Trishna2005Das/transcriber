#!/usr/bin/env python3
"""Minimal Python client for the ASR WebSocket + TTS HTTP endpoints.

Streams a 16 kHz mono WAV file (or 100 ms of silence if you don't give
it one) through `/ws/live`, prints the live transcript, then optionally
calls `/speak` to synthesise a fixed phrase.

Usage::

    # Set TRANSCRIBER_API_KEY in the env, or pass --token.
    python examples/python_client.py path/to/audio.wav
    python examples/python_client.py --no-audio          # just sends silence
    python examples/python_client.py --tts-only          # skip ASR
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import wave
from pathlib import Path

import httpx
import websockets


def _read_pcm_float32(path: Path) -> bytes:
    """Read a WAV file and return raw 16 kHz mono float32 little-endian bytes."""
    import numpy as np

    with wave.open(str(path), "rb") as w:
        if w.getframerate() != 16000:
            raise SystemExit(f"{path}: expected 16 kHz, got {w.getframerate()}")
        if w.getnchannels() != 1:
            raise SystemExit(f"{path}: expected mono, got {w.getnchannels()} channels")
        if w.getsampwidth() != 2:
            raise SystemExit(f"{path}: expected 16-bit PCM, got {w.getsampwidth() * 8}-bit")
        frames = w.readframes(w.getnframes())
    pcm_i16 = np.frombuffer(frames, dtype=np.int16)
    pcm_f32 = (pcm_i16.astype(np.float32) / 32768.0).tobytes()
    return pcm_f32


async def stream_asr(ws_url: str, token: str | None, audio_pcm: bytes) -> None:
    subprotocols = [f"bearer.{token}"] if token else None
    print(f"connecting {ws_url}")
    async with websockets.connect(
        ws_url,
        subprotocols=subprotocols,
        open_timeout=10.0,
    ) as ws:
        print("connected")

        async def sender():
            # 100 ms chunks = 1600 samples * 4 bytes (float32) = 6400 bytes
            CHUNK = 1600 * 4
            for i in range(0, len(audio_pcm), CHUNK):
                await ws.send(audio_pcm[i:i + CHUNK])
                await asyncio.sleep(0.1)
            # Trailing silence so the server's silence gate finalises.
            for _ in range(20):
                await ws.send(b"\x00" * CHUNK)
                await asyncio.sleep(0.1)

        async def receiver():
            transcript: list[str] = []
            try:
                while True:
                    msg = await asyncio.wait_for(ws.recv(), timeout=30.0)
                    data = json.loads(msg)
                    if data.get("status") == "rate_limited":
                        print("[server says rate-limited — backing off]")
                        continue
                    if data.get("committed"):
                        transcript.append(data["committed"])
                        print(f"  committed: {data['committed']}")
                    if data.get("unstable"):
                        print(f"  unstable:  {data['unstable']}", end="\r")
            except asyncio.TimeoutError:
                print("\nno frames for 30s — assuming idle, closing")
            except websockets.ConnectionClosed as e:
                print(f"\nserver closed: code={e.code} reason={e.reason!r}")
            print("\nfinal transcript:", " ".join(transcript))

        await asyncio.gather(sender(), receiver())


async def synth_tts(tts_url: str, token: str | None, text: str, out_path: Path) -> None:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.post(
            f"{tts_url}/speak",
            json={"text": text},
            headers=headers,
        )
        r.raise_for_status()
        out_path.write_bytes(r.content)
        print(f"wrote {out_path} ({len(r.content)} bytes)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", nargs="?", help="path to a 16 kHz mono WAV")
    parser.add_argument("--asr-url", default=os.environ.get("ASR_WS_URL", "ws://127.0.0.1:8000/ws/live"))
    parser.add_argument("--tts-url", default=os.environ.get("TTS_BASE_URL", "http://127.0.0.1:8001"))
    parser.add_argument("--token", default=os.environ.get("TRANSCRIBER_API_KEY"))
    parser.add_argument("--no-audio", action="store_true", help="send a few seconds of silence instead of a file")
    parser.add_argument("--tts-only", action="store_true", help="skip the ASR portion")
    parser.add_argument("--tts-text", default="Hello from the example client.")
    parser.add_argument("--tts-out", type=Path, default=Path("/tmp/transcriber-example.wav"))
    args = parser.parse_args()

    if not args.tts_only:
        if args.audio and not args.no_audio:
            pcm = _read_pcm_float32(Path(args.audio))
        else:
            # 3 s of silence as float32 little-endian.
            pcm = b"\x00\x00\x00\x00" * 16000 * 3
        try:
            asyncio.run(stream_asr(args.asr_url, args.token, pcm))
        except OSError as e:
            print(f"ASR client failed: {e}", file=sys.stderr)

    print("---")
    try:
        asyncio.run(synth_tts(args.tts_url, args.token, args.tts_text, args.tts_out))
    except httpx.HTTPStatusError as e:
        print(f"TTS request failed: {e.response.status_code} {e.response.text}", file=sys.stderr)
        return 1
    except OSError as e:
        print(f"TTS client failed: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
