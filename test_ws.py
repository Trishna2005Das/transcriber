import asyncio
import websockets
import numpy as np
import json

async def test():
    uri = "ws://localhost:8000/ws/live"
    async with websockets.connect(uri) as ws:
        for _ in range(5):
            fake_audio = np.random.randn(1600).astype("float32").tobytes()
            await ws.send(fake_audio)

            msg = await ws.recv()
            print(json.loads(msg))

asyncio.run(test())
