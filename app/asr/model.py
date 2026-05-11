# app/asr/model.py
from faster_whisper import WhisperModel
import os
import librosa
import numpy as np

DEVICE = "cuda"
MODEL_PATH = os.path.abspath("whisper-hinglish-ct2")

# Initialize model
model = WhisperModel(
    MODEL_PATH,
    device=DEVICE,
    compute_type="int8"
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
