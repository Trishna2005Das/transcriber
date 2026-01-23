# Single-pass transcription test (formerly streaming)
import librosa
import time
import os

from asr.model import transcribe
from asr.romanizer import enforce_roman
from asr.normalize import normalize

SR = 16000

def test_single_pass(path):
    if not os.path.exists(path):
        print(f"Error: File not found at {path}")
        return

    print(f"Loading {path}...")
    audio, _ = librosa.load(path, sr=SR)

    print("\n🔴 Transcription started (Single Pass)...\n")
    
    start = time.time()
    
    # 1. Transcribe (Internal VAD, Single Pass)
    raw = transcribe(audio)
    
    # 2. Post-processing
    roman = enforce_roman(raw)
    final = normalize(roman)
    
    latency = time.time() - start
    
    print(f"📝 Final Output: {final}")
    print(f"⏱ Latency: {latency:.2f}s")
    print("\n🟢 Ended.")

if __name__ == "__main__":
    test_single_pass("app/samples/sales_objection.wav")
