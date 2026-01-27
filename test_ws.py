import asyncio
import websockets
import soundfile as sf
import json
import numpy as np
from scipy.signal import resample_poly

async def test():
    uri = "ws://localhost:8000/ws/live"

    audio, sr = sf.read("app/samples/sales_objection.wav", dtype="float32")

    # 🔒 FORCE MONO
    if audio.ndim == 2:
        audio = np.mean(audio, axis=1)

    # 🔒 RESAMPLE TO 16k
    if sr != 16000:
        audio = resample_poly(audio, 16000, sr)

    async with websockets.connect(uri) as ws:
        for i in range(0, len(audio), 1600):  # 100 ms chunks
            chunk = audio[i:i+1600]
            await ws.send(chunk.astype("float32").tobytes())
            msg = await ws.recv()
            data = json.loads(msg)
            if data.get('committed'):
                print(f"Committed: {data.get('committed')}")
                print(f"Unstable:  {data.get('unstable')}")
                print(f"Buffer:    {data.get('buffer_seconds')}s")
                print("✅ COMMITTED TEXT DETECTED!")
                print("-" * 30)
            elif i % 16000 == 0: # Print status every second roughly
                 print(f"Buffer: {data.get('buffer_seconds')}s... Unstable: {data.get('unstable')}")

asyncio.run(test())
