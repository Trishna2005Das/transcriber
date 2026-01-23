import librosa
import time
import os

from asr.model import transcribe
from asr.romanizer import enforce_roman
from asr.bias import apply_bias
from asr.stitcher import stitch

CHUNK_SEC = 4.0
OVERLAP_SEC = 1.0
SR = 16000

def stream_audio(path):
    if not os.path.exists(path):
        print(f"Error: File not found at {path}")
        return

    print(f"Loading {path}...")
    audio, _ = librosa.load(path, sr=SR)

    chunk_size = int(CHUNK_SEC * SR)
    overlap = int(OVERLAP_SEC * SR)
    step = chunk_size - overlap

    buffer_text = ""
    t = 0

    print("\n🔴 Streaming started...\n")

    while t + chunk_size <= len(audio):
        chunk = audio[t : t + chunk_size]

        start = time.time()
        raw = transcribe(chunk)
        latency = time.time() - start

        roman = enforce_roman(raw)
        biased = apply_bias(roman)
        buffer_text = stitch(buffer_text, biased)

        print(f"⏱ {latency:.2f}s | 📝 {buffer_text}")

        t += step
        # Simulate real-time by sleeping only if processing was faster than chunk duration
        # But user requested "simulate live audio", so sleeping for chunk duration - overlap is reasonable 
        # to approximate the arrival of new data.
        time.sleep(CHUNK_SEC - OVERLAP_SEC) 

    print("\n🟢 Streaming ended.")

if __name__ == "__main__":
    # Adjusted path to match project structure
    stream_audio("app/samples/sales_objection.wav")
