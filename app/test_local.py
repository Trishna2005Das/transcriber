"""Manual smoke-test for the ASR → romanizer → bias pipeline.

Run from repo root with an explicit audio path:

    python -m app.test_local path/to/audio.wav

Use `tests/test_asr_pipeline.py` for an automated test (skipped when
no fixture is present).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import librosa

from app.asr.bias import apply_bias
from app.asr.model import transcribe
from app.asr.romanizer import enforce_roman


def test_audio(path: str) -> int:
    print(f"\n[TEST] Testing file: {path}")
    if not Path(path).is_file():
        print(f"[ERROR] file does not exist: {path}")
        return 1

    try:
        audio, sr = librosa.load(path, sr=16000)
    except Exception as e:
        print(f"[ERROR] loading audio: {e}")
        return 1
    print(f"   Audio loaded: {len(audio)} samples at {sr}Hz")

    try:
        raw = transcribe(audio)
    except Exception as e:
        print(f"[ERROR] ASR transcription: {e}")
        return 1
    print("[RAW] Raw ASR:", raw)

    try:
        roman = enforce_roman(raw)
    except Exception as e:
        print(f"[ERROR] Romanization: {e}")
        return 1

    try:
        biased = apply_bias(roman)
    except Exception as e:
        print(f"[ERROR] Bias application: {e}")
        return 1

    print("[FINAL] Final Output:", biased)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", help="path to a 16kHz mono WAV file")
    args = parser.parse_args()
    return test_audio(args.audio)


if __name__ == "__main__":
    sys.exit(main())
