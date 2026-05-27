# Benchmark harness

Compares the project's fine-tuned Hinglish ASR model against the obvious
alternatives — Whisper-large-v3 baseline, Sarvam saarika-v2, Deepgram
Nova-3 — on a curated set of Hinglish audio samples. Per the runbook
(GTM-1.2), this is the single most defensible asset to build cheaply,
and it's the artifact that decides whether to wrap Sarvam or keep
building the model.

## Layout

```
benchmark/
├── README.md
├── audio/                       ← .wav samples (NOT committed; gitignored)
├── data/
│   ├── README.md                ← annotation conventions (read first)
│   ├── loader.py                ← schema + validation
│   ├── manifest.example.jsonl   ← schema reference; committed
│   └── manifest.jsonl           ← actual samples (NOT committed)
├── backends.py                  ← ASR adapters
├── run.py                       ← CLI runner
└── results/                     ← timestamped JSON + Markdown outputs
```

**Before you add a single sample, read [benchmark/data/README.md](data/README.md).**
The conventions there (romanization, lowercase, sample rate, noise
profiles) are what makes the WER scoreboard meaningful.

## Quick start

1. Install the bench extra:

   ```bash
   pip install -e ".[asr,bench]"
   ```

2. Curate 50–100 Hinglish audio samples (≤ 2 min each, 16 kHz mono WAV).
   Spread them across noise profiles: clean studio, call-center
   landline (8 kHz upsampled), mobile speakerphone. Annotate code-switch
   density (low / medium / high). Drop the audio under `benchmark/audio/`.

3. Write a manifest at `benchmark/data/manifest.jsonl`. One JSON object per
   line — schema and conventions in `benchmark/data/README.md`. Example:

   ```json
   {"id": "s001", "audio": "benchmark/audio/s001.wav", "reference": "main aaj office nahi jaunga", "noise_profile": "clean", "code_switch_density": "high"}
   ```

   The loader (`benchmark/data/loader.py`) validates every line against
   a strict pydantic schema and checks audio shape (16 kHz / mono /
   length) before any backend runs.

4. Export the API keys for the hosted backends you want to compare
   against:

   ```bash
   export SARVAM_API_KEY=...
   export DEEPGRAM_API_KEY=...
   ```

   Backends without creds get auto-skipped — no need to comment out.

5. Run:

   ```bash
   python benchmark/run.py \
       --manifest benchmark/data/manifest.jsonl \
       --backends local,whisper-large-v3,sarvam,deepgram \
       --output benchmark/results/$(date +%F).json
   ```

   This emits both a JSON detail file and a `.md` summary table.

## Reading the output

The Markdown table is sorted by mean WER (lower = better). Targets from
the runbook:

- If `local` wins on > 60 % of samples: keep building the model; the
  benchmark IS your moat. Publish a public `/benchmark` page.
- If Sarvam beats `local` by > 5 WER points: stop fighting it, wrap
  their API, and focus the agent loop as the differentiator.

## What this harness does NOT do

- Speaker-aware WER (diarization).
- Real-time streaming latency — `latency_median_s` here is end-of-file
  wall-clock from each backend, NOT streaming first-token latency. For
  streaming benchmarks, instrument `app/streaming/server.py`'s
  `asr_transcription_latency_ms` histogram via Prometheus.
- Statistical significance tests. With 50–100 samples, eyeball-confidence
  intervals are fine for Phase 1; tighten later.
