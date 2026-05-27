"""Smoke tests for the benchmark manifest loader."""

from __future__ import annotations

import json
import wave
from pathlib import Path

import pytest

from benchmark.data import BenchmarkSample, ManifestValidationError, load_manifest, validate_audio


def _write_wav(path: Path, *, sample_rate: int = 16000, channels: int = 1, n_frames: int = 16000) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(b"\x00\x00" * n_frames * channels)


def _write_manifest(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


def test_load_manifest_happy_path(tmp_path: Path):
    audio_path = tmp_path / "benchmark/audio/s001.wav"
    _write_wav(audio_path)
    manifest = tmp_path / "benchmark/data/manifest.jsonl"
    _write_manifest(
        manifest,
        [
            {
                "id": "s001",
                "audio": "benchmark/audio/s001.wav",
                "reference": "main aaj office nahi jaunga",
                "noise_profile": "clean",
                "code_switch_density": "high",
            }
        ],
    )

    samples = load_manifest(manifest, repo_root=tmp_path)
    assert len(samples) == 1
    assert isinstance(samples[0], BenchmarkSample)
    assert samples[0].id == "s001"
    assert samples[0].noise_profile == "clean"


def test_load_manifest_rejects_duplicate_ids(tmp_path: Path):
    audio_path = tmp_path / "a.wav"
    _write_wav(audio_path)
    manifest = tmp_path / "m.jsonl"
    _write_manifest(
        manifest,
        [
            {"id": "x", "audio": "a.wav", "reference": "hi"},
            {"id": "x", "audio": "a.wav", "reference": "bye"},
        ],
    )
    with pytest.raises(ManifestValidationError) as exc:
        load_manifest(manifest, repo_root=tmp_path)
    assert any("duplicate id" in e for e in exc.value.errors)


def test_load_manifest_rejects_missing_audio(tmp_path: Path):
    manifest = tmp_path / "m.jsonl"
    _write_manifest(manifest, [{"id": "x", "audio": "nope.wav", "reference": "hi"}])
    with pytest.raises(ManifestValidationError) as exc:
        load_manifest(manifest, repo_root=tmp_path)
    assert any("audio not found" in e for e in exc.value.errors)


def test_load_manifest_rejects_invalid_enum(tmp_path: Path):
    audio_path = tmp_path / "a.wav"
    _write_wav(audio_path)
    manifest = tmp_path / "m.jsonl"
    _write_manifest(
        manifest,
        [{"id": "x", "audio": "a.wav", "reference": "hi", "noise_profile": "bogus"}],
    )
    with pytest.raises(ManifestValidationError) as exc:
        load_manifest(manifest, repo_root=tmp_path)
    assert any("schema error" in e for e in exc.value.errors)


def test_load_manifest_skips_comments_and_blanks(tmp_path: Path):
    audio_path = tmp_path / "a.wav"
    _write_wav(audio_path)
    manifest = tmp_path / "m.jsonl"
    manifest.write_text(
        "\n"
        "# this is a comment line, ignored\n"
        '{"id": "x", "audio": "a.wav", "reference": "hi"}\n'
        "\n"
    )
    samples = load_manifest(manifest, repo_root=tmp_path)
    assert len(samples) == 1


def test_validate_audio_rejects_wrong_sample_rate(tmp_path: Path):
    audio_path = tmp_path / "a.wav"
    _write_wav(audio_path, sample_rate=8000)
    manifest = tmp_path / "m.jsonl"
    _write_manifest(manifest, [{"id": "x", "audio": "a.wav", "reference": "hi"}])
    samples = load_manifest(manifest, repo_root=tmp_path)
    with pytest.raises(ManifestValidationError) as exc:
        validate_audio(samples[0], repo_root=tmp_path)
    assert any("sample_rate" in e for e in exc.value.errors)


def test_validate_audio_rejects_stereo(tmp_path: Path):
    audio_path = tmp_path / "a.wav"
    _write_wav(audio_path, channels=2)
    manifest = tmp_path / "m.jsonl"
    _write_manifest(manifest, [{"id": "x", "audio": "a.wav", "reference": "hi"}])
    samples = load_manifest(manifest, repo_root=tmp_path)
    with pytest.raises(ManifestValidationError) as exc:
        validate_audio(samples[0], repo_root=tmp_path)
    assert any("channels" in e for e in exc.value.errors)
