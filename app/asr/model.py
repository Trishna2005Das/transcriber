# app/asr/model.py
from faster_whisper import WhisperModel
import os
import librosa
import numpy as np

DEVICE = os.environ.get("ASR_DEVICE", "cuda")
COMPUTE_TYPE = os.environ.get("ASR_COMPUTE_TYPE", "int8")
MODEL_PATH = os.path.abspath(os.environ.get("WHISPER_MODEL_DIR", "whisper-hinglish-ct2"))

if not os.path.isdir(MODEL_PATH):
    raise FileNotFoundError(
        f"Whisper model directory not found at {MODEL_PATH!r}. "
        "Run `make download-model` (with WHISPER_MODEL_HF_REPO or "
        "WHISPER_MODEL_URL set) to fetch the weights, or set WHISPER_MODEL_DIR "
        "to point at an existing directory."
    )

# Initialize model
model = WhisperModel(
    MODEL_PATH,
    device=DEVICE,
    compute_type=COMPUTE_TYPE,
)

# HOTFIX: The converted model expects 128 mels (V3) but might default to 80 (V2).
if hasattr(model.feature_extractor, "mel_filters") and model.feature_extractor.mel_filters.shape[0] == 80:
    print("[ASR] WARNING: Detected 80 mels, patching to 128 to match V3 model weights.")
    model.feature_extractor.mel_filters = librosa.filters.mel(sr=16000, n_fft=400, n_mels=128)
    model.feature_extractor.n_mels = 128

def transcribe(audio: np.ndarray):
    """
    Single-pass transcription with internal VAD.
    """
    segments, _ = model.transcribe(
        audio,
        beam_size=1,
        vad_filter=True,
        temperature=0.0,
        suppress_tokens=[-1],
        condition_on_previous_text=False,
        no_repeat_ngram_size=5,
    )

    return " ".join(seg.text.strip() for seg in segments)
