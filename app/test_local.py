import librosa
from asr.model import transcribe
from asr.romanizer import enforce_roman
from asr.bias import apply_bias

def test_audio(path):
    print(f"\n🎧 Testing file: {path}")

    # Load audio with 16kHz sample rate (standard for most ASR models)
    try:
        audio, sr = librosa.load(path, sr=16000)
    except Exception as e:
        print(f"❌ Error loading audio file: {e}")
        return

    print(f"   Audio loaded: {len(audio)} samples at {sr}Hz")

    try:
        raw = transcribe(audio)
        print("🧠 Raw ASR:", raw)
    except Exception as e:
        print(f"❌ Error during ASR transcription: {e}")
        return

    try:
        roman = enforce_roman(raw)
        # print("   Romanized:", roman) # Optional debug
    except Exception as e:
        print(f"❌ Error during Romanization: {e}")
        return

    try:
        biased = apply_bias(roman)
        print("✅ Final Output:", biased)
    except Exception as e:
        print(f"❌ Error during Bias application: {e}")
        return

if __name__ == "__main__":
    # Ensure this path is correct relative to where the script is run
    test_audio("samples/sales_objection.wav")
