import io
import os
import platform
import shutil
import numpy as np
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel


def _ensure_espeak_on_path() -> None:
    """Coqui TTS shells out to `espeak-ng` for phoneme generation.

    On Linux/macOS we expect it on PATH already (`apt install espeak-ng` or
    `brew install espeak`). On Windows the installer puts it at a known
    location but doesn't always add it to PATH, so we probe and prepend.
    """
    if shutil.which("espeak-ng") or shutil.which("espeak"):
        return

    if platform.system() == "Windows":
        candidates = [
            r"C:\Program Files\eSpeak NG",
            r"C:\Program Files (x86)\eSpeak NG",
        ]
        for cand in candidates:
            if os.path.isdir(cand):
                os.environ["PATH"] = cand + os.pathsep + os.environ.get("PATH", "")
                if shutil.which("espeak-ng") or shutil.which("espeak"):
                    return

    raise RuntimeError(
        "espeak-ng not found on PATH. Install it before starting the TTS server:\n"
        "  Linux:   sudo apt install espeak-ng\n"
        "  macOS:   brew install espeak\n"
        "  Windows: https://github.com/espeak-ng/espeak-ng/releases"
    )


_ensure_espeak_on_path()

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
