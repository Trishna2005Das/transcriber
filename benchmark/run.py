#!/usr/bin/env python3
"""WER benchmark harness.

Reads a JSON-Lines manifest of audio + reference transcripts, runs each
sample through one or more ASR backends (your local fine-tuned model,
Whisper-large-v3, Sarvam, Deepgram), and reports WER/CER aggregates plus
a per-sample breakdown.

Manifest format (one JSON object per line, paths relative to repo root)::

    {"id": "s001", "audio": "benchmark/audio/s001.wav", "reference": "main aaj nahi aaunga"}
    {"id": "s002", "audio": "benchmark/audio/s002.wav", "reference": "office me kal milte hai"}

Usage::

    python benchmark/run.py \
        --manifest benchmark/manifest.jsonl \
        --backends local,whisper-large-v3,sarvam,deepgram \
        --output benchmark/results/$(date +%F).json

Results land at `benchmark/results/<name>.json` (per-sample) and
`benchmark/results/<name>.md` (aggregate table). The runbook recommends
publishing the markdown report on a public /benchmark page.

Required env (per backend):
- local: nothing; reads `whisper-hinglish-ct2/`
- whisper-large-v3: pulls the model on first run; needs internet + disk
- sarvam: `SARVAM_API_KEY` (https://www.sarvam.ai/)
- deepgram: `DEEPGRAM_API_KEY` (https://console.deepgram.com/)
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from dataclasses import asdict, dataclass
from pathlib import Path

from benchmark.backends import BACKENDS, Backend, timed_transcribe
from benchmark.data import (
    BenchmarkSample,
    ManifestValidationError,
    load_manifest as _load_manifest,
    validate_audio,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass
class SampleResult:
    sample_id: str
    backend: str
    reference: str
    hypothesis: str
    wer: float
    cer: float
    latency_s: float
    error: str | None = None


def load_manifest(path: Path, *, validate_audio_shape: bool = True) -> list[BenchmarkSample]:
    """Load + validate the manifest. Exits with a structured error report
    on any schema / referent / audio-shape problem."""
    try:
        samples = _load_manifest(path, repo_root=REPO_ROOT)
    except ManifestValidationError as e:
        sys.exit("manifest validation failed:\n" + "\n".join(e.errors))
    except FileNotFoundError:
        sys.exit(f"manifest not found: {path}")

    if validate_audio_shape:
        audio_problems: list[str] = []
        for s in samples:
            try:
                validate_audio(s, repo_root=REPO_ROOT)
            except ManifestValidationError as e:
                audio_problems.extend(e.errors)
        if audio_problems:
            sys.exit("audio validation failed:\n" + "\n".join(audio_problems))
    return samples


def select_backends(names: list[str]) -> list[Backend]:
    out: list[Backend] = []
    for name in names:
        cls = BACKENDS.get(name)
        if cls is None:
            sys.exit(f"unknown backend: {name} (known: {','.join(BACKENDS)})")
        instance = cls()
        if not instance.available():
            print(f"[skip] backend {name} not available (env/creds/model missing)")
            continue
        out.append(instance)
    return out


def score(reference: str, hypothesis: str) -> tuple[float, float]:
    """Return ``(wer, cer)``. Lower-cases and strips punctuation so
    "haan." vs "haan" doesn't count as a word error."""
    import jiwer

    transforms = jiwer.Compose(
        [
            jiwer.ToLowerCase(),
            jiwer.RemovePunctuation(),
            jiwer.RemoveMultipleSpaces(),
            jiwer.Strip(),
        ]
    )
    ref = transforms(reference)
    hyp = transforms(hypothesis)
    wer = jiwer.wer(ref, hyp) if ref else (0.0 if not hyp else 1.0)
    cer = jiwer.cer(ref, hyp) if ref else (0.0 if not hyp else 1.0)
    return wer, cer


def run(
    samples: list[BenchmarkSample],
    backends: list[Backend],
    progress: bool,
) -> list[SampleResult]:
    if progress:
        from tqdm import tqdm
        iterator = tqdm(samples, desc="samples")
    else:
        iterator = samples

    results: list[SampleResult] = []
    for sample in iterator:
        audio = REPO_ROOT / sample.audio
        for backend in backends:
            try:
                hypothesis, latency = timed_transcribe(backend, str(audio))
                wer, cer = score(sample.reference, hypothesis)
                results.append(
                    SampleResult(sample.id, backend.name, sample.reference, hypothesis, wer, cer, latency)
                )
            except Exception as e:
                traceback.print_exc()
                results.append(
                    SampleResult(
                        sample.id, backend.name, sample.reference, "", 1.0, 1.0, 0.0, error=str(e)
                    )
                )
    return results


def aggregate(results: list[SampleResult]) -> dict[str, dict[str, float]]:
    """Per-backend aggregate WER/CER/median latency."""
    from statistics import mean, median

    per_backend: dict[str, list[SampleResult]] = {}
    for r in results:
        per_backend.setdefault(r.backend, []).append(r)

    summary: dict[str, dict[str, float]] = {}
    for backend, rows in per_backend.items():
        ok_rows = [r for r in rows if r.error is None]
        summary[backend] = {
            "n_samples": len(rows),
            "n_ok": len(ok_rows),
            "wer_mean": round(mean(r.wer for r in ok_rows) if ok_rows else 1.0, 4),
            "cer_mean": round(mean(r.cer for r in ok_rows) if ok_rows else 1.0, 4),
            "wer_median": round(median(r.wer for r in ok_rows) if ok_rows else 1.0, 4),
            "latency_median_s": round(median(r.latency_s for r in ok_rows) if ok_rows else 0.0, 3),
        }
    return summary


def write_outputs(
    results: list[SampleResult],
    summary: dict[str, dict[str, float]],
    output: Path,
) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {"summary": summary, "results": [asdict(r) for r in results]},
            indent=2,
            ensure_ascii=False,
        )
    )

    md_path = output.with_suffix(".md")
    lines = [
        f"# Benchmark: {output.stem}",
        "",
        "| Backend | n | WER (mean) | CER (mean) | WER (median) | Latency (median s) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for backend, s in sorted(summary.items(), key=lambda kv: kv[1]["wer_mean"]):
        lines.append(
            f"| {backend} | {s['n_ok']}/{s['n_samples']} | "
            f"{s['wer_mean']:.3f} | {s['cer_mean']:.3f} | "
            f"{s['wer_median']:.3f} | {s['latency_median_s']:.2f} |"
        )
    md_path.write_text("\n".join(lines) + "\n")
    print(f"wrote {output} and {md_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument(
        "--backends",
        default=",".join(BACKENDS),
        help=f"comma-separated subset of: {','.join(BACKENDS)}",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("benchmark/results/latest.json"),
        help="output path (a sibling .md file is also written)",
    )
    parser.add_argument("--no-progress", action="store_true")
    parser.add_argument(
        "--skip-audio-validation",
        action="store_true",
        help="skip 16kHz/mono/length checks (e.g. when running against a "
             "synthetic manifest in CI)",
    )
    args = parser.parse_args()

    samples = load_manifest(args.manifest, validate_audio_shape=not args.skip_audio_validation)
    if not samples:
        sys.exit("manifest is empty")
    print(f"loaded {len(samples)} samples from {args.manifest}")

    backends = select_backends([b.strip() for b in args.backends.split(",") if b.strip()])
    if not backends:
        sys.exit("no available backends after filtering")
    print(f"running backends: {[b.name for b in backends]}")

    results = run(samples, backends, progress=not args.no_progress)
    summary = aggregate(results)
    print(json.dumps(summary, indent=2))

    write_outputs(results, summary, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
