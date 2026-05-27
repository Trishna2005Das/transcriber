"""Adaptive silence detection for the streaming ASR pipeline.

Replaces the previous fixed `SILENCE_ENERGY = 0.0002` magic constant, which
was a band-aid that papered over per-device differences in mic gain and
ambient noise floor. That fixed value had to be re-tuned every time the
mic, audio interface, or environment changed.

Design:
    1. High-pass the tail of the audio buffer to drop DC offset and HVAC
       rumble below ~80 Hz. Energy is computed on the filtered signal,
       not the raw PCM, so a DC-biased input doesn't read as constant
       "speech".

    2. Calibrate a noise-floor estimate over the first ~500 ms of the
       session, using the median energy across short windows so a single
       loud burst doesn't poison the baseline.

    3. silence_threshold = noise_floor * MULTIPLIER (default 3.0).

    4. While the gate is reading below threshold, the noise floor adapts
       via an EMA to track slow drift (e.g. AC turning on mid-call).
       Energy ABOVE threshold is NOT used to update the floor — speech
       can't raise its own bar.
"""

from __future__ import annotations

import numpy as np
from scipy import signal

SAMPLE_RATE = 16000
HP_CUTOFF_HZ = 80.0
CALIBRATION_DURATION_S = 0.5
DEFAULT_MULTIPLIER = 3.0
FLOOR_DECAY = 0.995
MIN_FLOOR = 1e-5


def _design_hp(sample_rate: int = SAMPLE_RATE, cutoff: float = HP_CUTOFF_HZ):
    """2nd-order Butterworth high-pass SOS coefficients."""
    return signal.butter(2, cutoff / (sample_rate / 2), btype="highpass", output="sos")


class SilenceGate:
    def __init__(
        self,
        sample_rate: int = SAMPLE_RATE,
        multiplier: float = DEFAULT_MULTIPLIER,
        calibration_duration_s: float = CALIBRATION_DURATION_S,
    ) -> None:
        self.sample_rate = sample_rate
        self.multiplier = multiplier
        self._sos = _design_hp(sample_rate)
        self._calibration_target_samples = int(sample_rate * calibration_duration_s)
        self._calibration_energies: list[float] = []
        self._calibration_consumed = 0
        self.noise_floor: float | None = None

    @property
    def calibrated(self) -> bool:
        return self.noise_floor is not None

    def _energy_hp(self, tail: np.ndarray) -> float:
        """Energy of the high-pass-filtered tail (RMS, float64 for stability)."""
        if tail.size == 0:
            return 0.0
        filtered = signal.sosfilt(self._sos, tail.astype(np.float64))
        return float(np.sqrt(np.mean(filtered**2)))

    def is_silence(self, tail: np.ndarray) -> tuple[bool, float, float]:
        """Returns ``(is_silence, energy, threshold)``.

        During calibration the gate is conservative — it never reports
        silence — so an early loud burst doesn't trip an utterance reset
        before the noise floor is known.
        """
        energy = self._energy_hp(tail)

        if not self.calibrated:
            self._calibration_energies.append(energy)
            self._calibration_consumed += int(tail.size)
            if self._calibration_consumed >= self._calibration_target_samples:
                self.noise_floor = max(
                    float(np.median(self._calibration_energies)),
                    MIN_FLOOR,
                )
            return (False, energy, float("inf"))

        threshold = max(self.noise_floor * self.multiplier, MIN_FLOOR)
        is_silent = energy < threshold

        # Only adapt the floor when we're in silence — never let speech
        # raise its own bar.
        if is_silent:
            self.noise_floor = max(
                FLOOR_DECAY * self.noise_floor + (1.0 - FLOOR_DECAY) * energy,
                MIN_FLOOR,
            )

        return (is_silent, energy, threshold)
