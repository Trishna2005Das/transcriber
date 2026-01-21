import torch
from transformers import pipeline

DEVICE = "cuda" if torch.cuda.is_available() else "cpu"

print(f"[ASR] Using device: {DEVICE}")

asr_pipe = pipeline(
    "automatic-speech-recognition",
    model="Oriserve/Whisper-Hindi2Hinglish-Apex",
    device=0 if DEVICE == "cuda" else -1,
    torch_dtype=torch.float16 if DEVICE == "cuda" else torch.float32,
)

def transcribe(audio_array, sample_rate=16000):
    result = asr_pipe(
        audio_array,
        generate_kwargs={"task": "transcribe"}
    )
    return result["text"]
