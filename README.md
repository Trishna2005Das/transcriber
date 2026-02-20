# 🏗️ Architecture Overview

The project is a real-time Hinglish (Hindi + English) ASR (Automatic Speech Recognition) system built on FastAPI + WebSockets + faster-whisper. It uses a fine-tuned Whisper V3 model (CTranslate2 INT8 quantized) for low-latency streaming transcription.

```
transcriber/
├── app/
│   ├── main.py              ← FastAPI entrypoint (batch mode)
│   ├── ws/
│   │   └── stream.py        ← WebSocket handler (batch pipeline)
│   ├── asr/                  ← Core ASR post-processing
│   │   ├── model.py          ← Whisper model loader + single-pass transcribe()
│   │   ├── stitcher.py       ← Merges overlapping transcripts
│   │   ├── romanizer.py      ← Devanagari → Roman transliteration
│   │   ├── normalize.py      ← Simple phrase corrections
│   │   ├── fuzzy_normalizer.py ← Advanced fuzzy matching + Hinglish vocab
│   │   └── bias.py           ← Placeholder for word-bias overrides
│   └── streaming/            ← Live streaming pipeline
│       ├── __init__.py
│       ├── buffer.py         ← AudioBuffer (accumulate/trim PCM)
│       ├── engine.py         ← StreamingEngine (word-level commit logic)
│       ├── server.py         ← FastAPI + WebSocket /ws/live endpoint
│       └── hinglish_normalizer.py ← Hindi script → Roman cleanup
├── whisper-hinglish-ct2/     ← Fine-tuned CTranslate2 model weights
├── requirements.txt
├── run.sh
└── test_ws.py / test_normalization_fix.py
```

## 🔀 Two Parallel Pipelines

### 1. Batch Pipeline (`main.py` → `ws/stream.py`)
- **Endpoint:** `ws://…/ws/transcribe`
- **Flow:** Receives audio chunks → resamples 48 kHz→16 kHz → `transcribe()` full decode → `enforce_roman()` → `apply_bias()` → `stitch()` with previous → sends merged text
- Simpler, processes each chunk independently and stitches results

### 2. Streaming Pipeline (`streaming/server.py`) ← This is the active/primary one
- **Endpoint:** `ws://…/ws/live`
- **Flow:**
  1. **AudioBuffer** accumulates incoming PCM float32 audio
  2. Waits until ≥3s of audio is buffered
  3. Runs `batch_transcribe()` on the *entire* buffer each time
  4. Applies `fuzzy_normalizer.normalize_text()` for post-processing
  5. Uses a **stability margin** (last 3 words are "unstable") to avoid committing flickering words
  6. Sends `{ committed, unstable }` JSON to the client
  7. Trims buffer when >30s to prevent memory growth

## 🧩 Key Components

| Component | File | Purpose |
|---|---|---|
| **Model Loader** | `asr/model.py` | Loads `faster-whisper` with INT8 quant, patches mel filters for V3 |
| **StreamingEngine** | `streaming/engine.py` | Word-level timestamp tracking, monotonic commit, consecutive dedup, prompt-based context (currently unused by `server.py`) |
| **AudioBuffer** | `streaming/buffer.py` | Manages a growing numpy float32 audio array with `add/get/trim/clear` |
| **Stitcher** | `asr/stitcher.py` | 6-case transcript merge (prefix extension, suffix-prefix overlap, containment, etc.) |
| **Fuzzy Normalizer** | `asr/fuzzy_normalizer.py` | Main post-processor: word-split fixes → fuzzy spell correction (rapidfuzz) → domain phrase corrections |
| **Romanizer** | `asr/romanizer.py` | Converts Devanagari script to romanized Hinglish via `indic_transliteration` |
| **Hinglish Normalizer** | `streaming/hinglish_normalizer.py` | Dict-based Hindi→Roman mapping + non-ASCII cleanup (currently not imported in `server.py`) |
| **Normalize** | `asr/normalize.py` | Lightweight phrase map corrections (subset of fuzzy_normalizer) |
| **Bias** | `asr/bias.py` | Placeholder — no-op currently |

## ⚠️ Things Worth Noting

1. **Dual model loading:** Both `asr/model.py` and `streaming/server.py` load their own `WhisperModel` instance — if both are imported, the model loads **twice** into GPU memory.
2. **`StreamingEngine` is defined but unused** — `server.py` implements its own inline stability-margin logic instead of using `engine.py`'s class.
3. **`hinglish_normalizer.py`** exists in `streaming/` but isn't imported by `server.py` — it may be a leftover from an earlier phase.
4. **`normalize.py` vs `fuzzy_normalizer.py`** — two overlapping normalizers exist; only `fuzzy_normalizer` is used by the streaming pipeline.
