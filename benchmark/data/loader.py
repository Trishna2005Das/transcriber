"""Benchmark manifest loader + schema validation.

A manifest is a JSON Lines file (`benchmark/data/manifest.jsonl`) where
each line is a :class:`BenchmarkSample`. The loader fails loudly on:

- duplicate sample ids
- references to non-existent audio files
- audio at the wrong sample rate / channel count (when ``validate_audio``
  is called, which the CLI runner does by default)
- invalid enum values for `noise_profile` / `code_switch_density`

The annotation conventions every contributor must follow are documented
in `benchmark/data/README.md`. WER numbers from a manifest that mixes
conventions are not comparable across runs.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

NoiseProfile = Literal[
    "clean",
    "call-center",
    "mobile-speakerphone",
    "background-music",
    "noisy-outdoor",
]
CodeSwitchDensity = Literal["low", "medium", "high"]


class BenchmarkSample(BaseModel):
    """One row of the manifest. See conventions doc for field semantics."""

    id: str = Field(..., min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.\-]+$")
    audio: str
    reference: str = Field(..., min_length=1)
    noise_profile: NoiseProfile = "clean"
    code_switch_density: CodeSwitchDensity = "medium"
    duration_s: float | None = Field(default=None, gt=0, le=180)
    notes: str | None = None

    @field_validator("reference")
    @classmethod
    def _no_control_chars(cls, v: str) -> str:
        if any(ord(c) < 0x20 and c not in "\n\r\t" for c in v):
            raise ValueError("reference contains control characters")
        return v


class ManifestValidationError(Exception):
    """Raised with a structured list of per-line errors."""

    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


def load_manifest(
    path: str | Path,
    *,
    repo_root: str | Path | None = None,
    require_audio_exists: bool = True,
) -> list[BenchmarkSample]:
    """Parse + validate a manifest. Audio paths are resolved relative to
    ``repo_root`` (defaults to the manifest's grand-parent so the standard
    `benchmark/data/manifest.jsonl` layout works out of the box)."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    repo_root = Path(repo_root) if repo_root else path.resolve().parent.parent.parent

    samples: list[BenchmarkSample] = []
    seen_ids: set[str] = set()
    errors: list[str] = []

    with open(path) as f:
        for line_no, raw in enumerate(f, start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            try:
                data = json.loads(line)
            except json.JSONDecodeError as e:
                errors.append(f"{path}:{line_no}: invalid JSON ({e.msg})")
                continue
            try:
                sample = BenchmarkSample.model_validate(data)
            except ValidationError as e:
                errors.append(f"{path}:{line_no}: schema error: {e}")
                continue

            if sample.id in seen_ids:
                errors.append(f"{path}:{line_no}: duplicate id {sample.id!r}")
                continue
            seen_ids.add(sample.id)

            if require_audio_exists:
                audio_path = (repo_root / sample.audio).resolve()
                if not audio_path.is_file():
                    errors.append(
                        f"{path}:{line_no}: audio not found at {audio_path}"
                    )
                    continue

            samples.append(sample)

    if errors:
        raise ManifestValidationError(errors)
    return samples


def validate_audio(
    sample: BenchmarkSample,
    *,
    repo_root: str | Path,
    expected_sample_rate: int = 16000,
    expected_channels: int = 1,
    max_duration_s: float = 180.0,
) -> None:
    """Sanity-check a single audio file. Raises ``ManifestValidationError``
    with a one-element list on the first violation."""
    try:
        import soundfile as sf
    except ImportError as e:
        raise RuntimeError("soundfile not installed; pip install -e \".[bench]\"") from e

    audio_path = (Path(repo_root) / sample.audio).resolve()
    info = sf.info(str(audio_path))
    problems: list[str] = []
    if info.samplerate != expected_sample_rate:
        problems.append(
            f"sample {sample.id}: sample_rate={info.samplerate} "
            f"(expected {expected_sample_rate}); resample before benchmarking"
        )
    if info.channels != expected_channels:
        problems.append(
            f"sample {sample.id}: channels={info.channels} "
            f"(expected {expected_channels} mono); downmix before benchmarking"
        )
    duration = info.frames / max(info.samplerate, 1)
    if duration > max_duration_s:
        problems.append(
            f"sample {sample.id}: duration={duration:.1f}s exceeds "
            f"max {max_duration_s}s"
        )
    if problems:
        raise ManifestValidationError(problems)
