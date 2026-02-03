# test_ws.py
import asyncio
import websockets
import soundfile as sf
import json
import numpy as np
from scipy.signal import resample_poly
import time

async def test():
    uri = "ws://localhost:8000/ws/live"

    audio, sr = sf.read("app/samples/sales_objection.wav", dtype="float32")

    # Force mono
    if audio.ndim == 2:
        audio = np.mean(audio, axis=1)

    # Resample to 16k
    if sr != 16000:
        audio = resample_poly(audio, 16000, sr)

    # Track full transcript
    full_transcript = ""
    
    async with websockets.connect(
        uri, 
        ping_interval=20,
        ping_timeout=30
    ) as ws:
        start_time = time.time()
        
        for i in range(0, len(audio), 1600):  # 100 ms chunks
            chunk = audio[i:i+1600]
            
            # ✅ SIMULATE REAL-TIME: Wait until actual time matches audio time
            expected_time = i / 16000  # Audio timestamp
            elapsed = time.time() - start_time
            sleep_time = expected_time - elapsed
            
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)
            
            await ws.send(chunk.astype("float32").tobytes())
            msg = await ws.recv()
            data = json.loads(msg)
            
            # Update full transcript when new text is committed
            if data.get('committed'):
                full_transcript = (full_transcript + " " + data.get('committed')).strip()
            
            # Display current state (like Google Meet)
            unstable = data.get('unstable', '')
            
            # Clear line and show accumulated + unstable
            if full_transcript or unstable:
                display = full_transcript
                if unstable:
                    display = (display + " " + unstable).strip()
                
                # Clear previous line and print new one
                print(f"\r{display}", end='', flush=True)
            
            # Print newline every second for readability
            if i % 16000 == 0 and i > 0:
                print()  # New line

        print()  # Final newline
        print("\n" + "="*50)
        print("FINAL TRANSCRIPT:")
        print(full_transcript)
        print("="*50)

asyncio.run(test())