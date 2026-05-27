"""Unit tests for app.streaming.silence_gate.SilenceGate."""

from __future__ import annotations

import numpy as np
import pytest

from app.streaming.silence_gate import SilenceGate


SR = 16000


def _white_noise(seconds: float, amplitude: float, seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    n = int(SR * seconds)
    return (rng.standard_normal(n) * amplitude).astype(np.float32)


def _calibrate(gate: SilenceGate, seconds: float, amplitude: float) -> None:
    audio = _white_noise(seconds, amplitude)
    # Feed in 100ms windows like the server does.
    win = int(0.1 * SR)
    for start in range(0, len(audio), win):
        gate.is_silence(audio[start : start + win])


def test_calibration_is_conservative_until_done():
    gate = SilenceGate()
    # First very short window — gate has not yet seen enough audio.
    chunk = _white_noise(0.1, 0.0005)
    is_silent, _, _ = gate.is_silence(chunk)
    assert is_silent is False  # never report silence before calibrated
    assert not gate.calibrated


def test_calibrates_then_classifies_silence_below_threshold():
    gate = SilenceGate(multiplier=3.0)
    _calibrate(gate, seconds=0.6, amplitude=0.0005)
    assert gate.calibrated
    quiet = _white_noise(0.1, 0.0005, seed=1)
    is_silent, energy, threshold = gate.is_silence(quiet)
    assert threshold > 0
    assert is_silent, f"expected silence: energy={energy} threshold={threshold}"


def test_classifies_speech_above_threshold():
    gate = SilenceGate(multiplier=3.0)
    _calibrate(gate, seconds=0.6, amplitude=0.0005)
    loud = _white_noise(0.1, 0.05, seed=2)  # 100x louder than calibration
    is_silent, energy, threshold = gate.is_silence(loud)
    assert not is_silent
    assert energy > threshold


def test_floor_does_not_rise_during_speech():
    gate = SilenceGate(multiplier=3.0)
    _calibrate(gate, seconds=0.6, amplitude=0.0005)
    floor_before = gate.noise_floor
    # Push 1s of loud audio.
    for _ in range(10):
        gate.is_silence(_white_noise(0.1, 0.05, seed=3))
    # Floor should not have moved upward.
    assert gate.noise_floor <= floor_before + 1e-9


def test_floor_adapts_downward_in_persistent_silence():
    gate = SilenceGate(multiplier=3.0)
    _calibrate(gate, seconds=0.6, amplitude=0.001)
    floor_before = gate.noise_floor
    # Switch to a much quieter room.
    for _ in range(200):
        gate.is_silence(_white_noise(0.1, 0.0001, seed=4))
    # EMA pulls the floor downward toward the new ambient level.
    assert gate.noise_floor < floor_before


def test_zero_input_returns_zero_energy():
    gate = SilenceGate()
    _, energy, _ = gate.is_silence(np.zeros(int(0.1 * SR), dtype=np.float32))
    assert energy == pytest.approx(0.0, abs=1e-9)
