"""Benchmark dataset schema, loader, and conventions.

See `benchmark/data/README.md` for the annotation conventions every
contributor must follow when adding samples.
"""

from benchmark.data.loader import (
    BenchmarkSample,
    ManifestValidationError,
    load_manifest,
    validate_audio,
)

__all__ = [
    "BenchmarkSample",
    "ManifestValidationError",
    "load_manifest",
    "validate_audio",
]
