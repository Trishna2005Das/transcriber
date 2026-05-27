"""Microphone diagnostic: records 3 s and reports calibrated noise floor
and post-calibration energies through the same SilenceGate used by the
streaming ASR server.

Run from repo root with the agent extras installed::

    python test_mic.py
"""

from __future__ import annotations

import sys

import numpy as np
import sounddevice as sd

from app.streaming.silence_gate import SilenceGate


def test_mic(duration_s: float = 3.0, sample_rate: int = 16000) -> int:
    print("Testing default microphone…")
    print(f"Default device: {sd.default.device}")
    print(f"\nSPEAK NOW for {duration_s:.0f} seconds…")
    try:
        audio = sd.rec(int(sample_rate * duration_s), samplerate=sample_rate, channels=1, dtype="float32")
        sd.wait()
    except Exception as e:
        print(f"Error testing microphone: {e}")
        return 1

    audio = audio[:, 0]
    raw_rms = float(np.sqrt(np.mean(audio**2)))
    print(f"\n✅ Recording finished. Raw RMS: {raw_rms:.6f}")

    if raw_rms == 0.0:
        print("\n❌ COMPLETE SILENCE DETECTED (RMS = 0.0).")
        print(
            "Python is not receiving any audio. On Windows, allow desktop apps to access "
            "the microphone in Privacy settings, or pick the correct default device."
        )
        return 1

    # Stream the recording through the same gate the server uses, in
    # 100 ms windows, to mirror what production sees.
    gate = SilenceGate(sample_rate=sample_rate)
    window = int(0.1 * sample_rate)
    silent_windows = 0
    voiced_windows = 0
    peak_energy = 0.0
    for start in range(0, len(audio), window):
        chunk = audio[start : start + window]
        is_silent, energy, _threshold = gate.is_silence(chunk)
        peak_energy = max(peak_energy, energy)
        if gate.calibrated:
            if is_silent:
                silent_windows += 1
            else:
                voiced_windows += 1

    print(f"Calibrated noise floor: {gate.noise_floor:.6f}")
    print(f"Adaptive threshold (×{gate.multiplier:.1f}): {(gate.noise_floor or 0) * gate.multiplier:.6f}")
    print(f"Peak high-pass energy:   {peak_energy:.6f}")
    print(f"Windows voiced / silent: {voiced_windows} / {silent_windows}")

    if voiced_windows == 0:
        print(
            "\n⚠️  No window exceeded the adaptive threshold. Either the room is silent or "
            "the mic gain is very low — speak louder or raise the input level."
        )
        return 1

    print("\n✅ Microphone is producing speech-level energy.")
    return 0


if __name__ == "__main__":
    sys.exit(test_mic())
