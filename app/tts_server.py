import io
import os
import sys
import numpy as np
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

# Ensure espeak-ng is in the system PATH so TTS can find it
os.environ["PATH"] += os.pathsep + r"C:\Program Files\eSpeak NG"

from TTS.api import TTS

app = FastAPI(title="TTS Server")

print("⏳ Loading TTS model...")
tts = TTS(
    model_name="tts_models/en/vctk/vits",
    progress_bar=False,
    gpu=False
)
print("✅ TTS Model loaded!")


class SpeakRequest(BaseModel):
    text: str
    speaker: str = "p225"  # Default VCTK speaker


@app.post("/speak")
async def speak(request: SpeakRequest):
    """Generate speech from text and return WAV audio bytes."""
    import soundfile as sf

    wav = tts.tts(text=request.text, speaker=request.speaker)
    audio = np.array(wav, dtype=np.float32)

    # Write to in-memory WAV buffer
    buffer = io.BytesIO()
    sf.write(buffer, audio, tts.synthesizer.output_sample_rate, format="WAV")
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type="audio/wav",
        headers={"Content-Disposition": "inline; filename=speech.wav"}
    )


@app.get("/health")
async def health():
    return {"status": "ok", "model": "tts_models/en/vctk/vits"}
