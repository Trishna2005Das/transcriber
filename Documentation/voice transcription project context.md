# Project Report: Hinglish Real-Time Transcriber

This report provides a detailed breakdown of the codebase architecture, modules, processing flows, and next steps for the Hinglish Real-Time Transcriber.

---

## 1. System Overview & Architecture

The project is a high-performance, real-time Speech-to-Text (ASR) transcription server tailored for **Hinglish** (a blend of Hindi and English). It is powered by `faster-whisper` running on NVIDIA GPU hardware (CUDA) and exposes low-latency WebSocket interfaces via FastAPI.

### Component Diagram

```mermaid
graph TD
    Client["Client (e.g., test_ws.py)"] -- "Audio Stream (WebSocket)" --> API["FastAPI Server"]
    API -- "/ws/live" --> StreamingServer["server.py (Real-time Batch)"]
    API -- "/ws/transcribe" --> MainStream["stream.py (Chunk Resampler)"]
    
    StreamingServer --> Buffer["AudioBuffer (buffer.py)"]
    StreamingServer --> Whisper["WhisperModel (model.py)"]
    StreamingServer --> FuzzyNormalizer["FuzzyNormalizer (fuzzy_normalizer.py)"]
    
    MainStream --> Resampler["librosa.resample"]
    MainStream --> Romanizer["enforce_roman (romanizer.py)"]
    MainStream --> Bias["apply_bias (bias.py)"]
    MainStream --> Stitcher["stitch (stitcher.py)"]
```

---

## 2. Component Directory

| Module / File | Description | Status |
| :--- | :--- | :--- |
| [main.py](file:///c:/Users/trish/Desktop/transcriber/app/main.py) | Entrypoint for FastAPI exposing `/ws/transcribe` | **Complete** |
| [app.py](file:///c:/Users/trish/Desktop/transcriber/app/app.py) | Bootstraps the application, importing the `/ws/live` app | **Complete** |
| [model.py](file:///c:/Users/trish/Desktop/transcriber/app/asr/model.py) | Loads `faster-whisper` weights and patches Whisper V3 128-mel compatibility | **Complete** |
| [fuzzy_normalizer.py](file:///c:/Users/trish/Desktop/transcriber/app/asr/fuzzy_normalizer.py) | RapidFuzz-based vocabulary correction and compound word reconstruction | **Complete** |
| [stitcher.py](file:///c:/Users/trish/Desktop/transcriber/app/asr/stitcher.py) | Merges successive, overlapping ASR transcription frames | **Complete** |
| [romanizer.py](file:///c:/Users/trish/Desktop/transcriber/app/asr/romanizer.py) | Converts native Devanagari script to Roman script using HK scheme | **Complete** |
| [bias.py](file:///c:/Users/trish/Desktop/transcriber/app/asr/bias.py) | Placeholder module for contextual hotword biasing | *Placeholder* |
| [buffer.py](file:///c:/Users/trish/Desktop/transcriber/app/streaming/buffer.py) | Ring-like accumulation buffer for PCM audio streaming | **Complete** |
| [engine.py](file:///c:/Users/trish/Desktop/transcriber/app/streaming/engine.py) | Alternate incremental streaming orchestrator with silence detection | *Unused in prod* |

---

## 3. Data Processing Flows

### A. The `/ws/live` Endpoint Flow

This endpoint processes a growing buffer of audio from a persistent connection:

```mermaid
sequenceDiagram
    participant Client
    participant Server
    participant Buffer
    participant ASR
    participant Normalizer

    Client->>Server: Send Audio Bytes (Float32 PCM)
    Server->>Buffer: Accumulate in AudioBuffer
    Note over Server: If buffer < 3.0 seconds, skip inference
    Server->>ASR: Transcribe Entire Buffer (VAD Filtered)
    ASR-->>Server: Raw Transcription String
    Server->>Normalizer: normalize_text() (Clean, Fuzzy Spellcheck, Phrase Map)
    Normalizer-->>Server: Clean Transcribed Words
    Note over Server: Partition: Keep last 3 words as 'unstable' (preview)
    Server->>Client: Send JSON (committed & unstable parts)
    Note over Server: If buffer > 30s, trim first 20s and reset stability index
```

> [!NOTE]
> By re-running ASR on the whole buffer and employing a stability margin, the model has the opportunity to retroactively correct previous words based on future semantic context.

---

## 4. Key Algorithms & Implementation Details

### A. Mel Filter Compatibility Patch
Whisper V3 models use a 128-mel channel feature extractor, while many library wrappers default to Whisper V2’s 80-mel filter. Without correction, this mismatch causes silence or gibberish.

The model loader [model.py](file:///c:/Users/trish/Desktop/transcriber/app/asr/model.py) dynamically intercepts this:
```python
if hasattr(model.feature_extractor, "mel_filters") and model.feature_extractor.mel_filters.shape[0] == 80:
    print("[ASR] ⚠️ Detected 80 mels, patching to 128 to match V3 model weights.")
    model.feature_extractor.mel_filters = librosa.filters.mel(sr=16000, n_fft=400, n_mels=128)
    model.feature_extractor.n_mels = 128
```

### B. Fuzzy Normalizer & Word Joiner
The ASR model frequently misrecognizes or splits common Hinglish terms. The [fuzzy_normalizer.py](file:///c:/Users/trish/Desktop/transcriber/app/asr/fuzzy_normalizer.py) applies a multi-step pipeline:

1. **Word Joiner**: Corrects split verb inflections and key phrases (e.g., `["lock", "check"]` $\to$ `"logs check"`, `["sak", "te"]` $\to$ `"sakte"`).
2. **Fuzzy Spelling Correction**: Compares unrecognized words against `HINGLISH_VOCAB` using the Levenshtein distance-based Levenshtein Ratio (`rapidfuzz.fuzz.ratio`). If the similarity is $\ge 80\%$, the word is corrected.
3. **Phrase Corrections**: Replaces domain phrasing (e.g., `"chahta bhai"` $\to$ `"chota bhai"`, `"unting ke baad"` $\to$ `"meeting ke baad"`).

### C. Transcription Stitching
When audio chunks are transcribed independently (such as in `/ws/transcribe`), the system must reconstruct a coherent narrative from overlapping segments. The [stitcher.py](file:///c:/Users/trish/Desktop/transcriber/app/asr/stitcher.py) applies 6 sequential heuristic cases:
* **Exact match/Prefix subset**: Returns the longer match.
* **Growing buffer**: Checks if the new transcription starts with the previous text.
* **Common Prefix**: Finds the largest shared starting sequence.
* **Suffix-Prefix overlap**: Checks if the end of the previous string matches the start of the current string.
* **Strict containment**: Ignores if the new result is fully enclosed in the previous transcription.

---

## 5. Areas for Optimization & Todo Items

> [!WARNING]
> These parts are either stubs or require code integration.

1. **Contextual Biasing Implementation** ([bias.py](file:///c:/Users/trish/Desktop/transcriber/app/asr/bias.py)):
   * *Status*: Empty stub.
   * *Action*: Implement hotword boosting or dictionary lookup mappings to force Whisper to prioritize specific vocabulary items (e.g., custom company names, product codes).
2. **Unused StreamingEngine Integration** ([engine.py](file:///c:/Users/trish/Desktop/transcriber/app/streaming/engine.py)):
   * *Status*: Built but bypassed by `server.py` in favor of simpler full-buffer batch ASR.
   * *Action*: Migrate the server to use `StreamingEngine` to leverage its energy-based silence suppression (`energy < 0.005`) and monotonic alignment filters.
3. **Session Persistence**:
   * *Status*: Database file `sessions.db` is present, but no Python modules interface with it.
   * *Action*: Add SQLite database connectors (e.g., using `SQLAlchemy` or `aiosqlite`) to save completed transcription history, timestamps, and client metadata.
