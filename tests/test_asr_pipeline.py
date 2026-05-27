"""Integration test for the ASR → romanizer → bias pipeline.

Skipped automatically when neither a fixture nor the WHISPER_HINGLISH_TEST_AUDIO
env var is configured. To run locally:

    WHISPER_HINGLISH_TEST_AUDIO=/path/to/sample.wav pytest tests/test_asr_pipeline.py
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

FIXTURE = Path(__file__).parent / "fixtures" / "sample.wav"


def _resolve_audio() -> Path | None:
    override = os.environ.get("WHISPER_HINGLISH_TEST_AUDIO")
    if override:
        p = Path(override)
        return p if p.is_file() else None
    return FIXTURE if FIXTURE.is_file() else None


@pytest.mark.skipif(
    _resolve_audio() is None,
    reason="No test audio available. Set WHISPER_HINGLISH_TEST_AUDIO or drop a file at tests/fixtures/sample.wav",
)
def test_asr_pipeline_smoke() -> None:
    audio_path = _resolve_audio()
    assert audio_path is not None  # for type-checkers; skip already handled
    # Imports are lazy so the test file is importable without ML deps.
    import librosa

    from app.asr.bias import apply_bias
    from app.asr.model import transcribe
    from app.asr.romanizer import enforce_roman

    audio, sr = librosa.load(str(audio_path), sr=16000)
    assert sr == 16000
    assert len(audio) > 0

    raw = transcribe(audio)
    assert isinstance(raw, str)

    roman = enforce_roman(raw)
    assert isinstance(roman, str)

    biased = apply_bias(roman)
    assert isinstance(biased, str)
