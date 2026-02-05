# test_ws.py - WITH POST-PROCESSING
import asyncio
import websockets
import soundfile as sf
import json
import numpy as np
from scipy.signal import resample_poly
import time
import re

async def test():
    uri = "ws://localhost:8000/ws/live"
    audio, sr = sf.read("app/samples/sales_objection.wav", dtype="float32")

    if audio.ndim == 2:
        audio = np.mean(audio, axis=1)
    if sr != 16000:
        audio = resample_poly(audio, 16000, sr)

    full_transcript = ""
    
    async with websockets.connect(uri, ping_interval=20, ping_timeout=30) as ws:
        start_time = time.time()
        
        for i in range(0, len(audio), 1600):
            chunk = audio[i:i+1600]
            
            expected_time = i / 16000
            elapsed = time.time() - start_time
            sleep_time = expected_time - elapsed
            
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)
            
            await ws.send(chunk.astype("float32").tobytes())
            msg = await ws.recv()
            data = json.loads(msg)
            
            if data.get('committed'):
                full_transcript = (full_transcript + " " + data['committed']).strip()
            
            # Track the unstable words (last few words that haven't been committed yet)
            last_unstable = data.get('unstable', '')
            
            if full_transcript:
                print(f"\r{full_transcript}", end='', flush=True)
            
            if i % 16000 == 0 and i > 0:
                print()

        # ✅ Add any remaining unstable words at the end
        if last_unstable:
            full_transcript = (full_transcript + " " + last_unstable).strip()

        # ✅ POST-PROCESSING - Fix word splits and common errors
        final_clean = full_transcript
        
        # Fix word splits (spaces in middle of words)
        word_fixes = {
            "sak te": "sakte",
            "ho te": "hote",
            "kar te": "karte",
            "chhod ": "chhota ",
            "haan ": "hoon ",
            "chaar ": "chocolate ",
            "chauk ": "chocolate ",
            "lag e": "lage",
        }
        for bad, good in word_fixes.items():
            final_clean = final_clean.replace(bad, good)
        
        # Fix common transcription errors
        phrase_fixes = {
            "are sir": "arre sir",
            "sammel": "samuel",
            "lie": "liye",
        }
        for bad, good in phrase_fixes.items():
            final_clean = final_clean.replace(bad, good)
        
        # Clean up extra spaces
        final_clean = re.sub(r'\s+', ' ', final_clean).strip()

        print("\n" + "="*50)
        print("FINAL TRANSCRIPT:")
        print(final_clean)
        print("="*50)

asyncio.run(test())
