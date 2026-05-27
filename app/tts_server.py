import io
import os
import platform
import shutil
import time
import numpy as np
from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.auth import ApiKey, get_bucket, init_auth_db, require_api_key
from app.logging_config import configure_logging, get_logger
from app.metrics import (
    attach_metrics_endpoint,
    tts_rate_limited_total,
    tts_synthesis_latency_ms,
    tts_synthesis_total,
)
from app.tracing import setup_tracing

configure_logging()
log = get_logger(__name__)
init_auth_db()

# Rate limit per key: capacity 5 burst, refill 1/sec.
_TTS_BUCKET = get_bucket(
    "tts.speak",
    capacity=int(os.environ.get("TTS_RATE_BURST", "5")),
    refill_per_sec=float(os.environ.get("TTS_RATE_PER_SEC", "1.0")),
)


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
attach_metrics_endpoint(app)
setup_tracing("transcriber-tts", app)

TTS_MODEL_NAME = os.environ.get("TTS_MODEL_NAME", "tts_models/en/vctk/vits")
TTS_USE_GPU = os.environ.get("TTS_USE_GPU", "false").lower() == "true"
MAX_TEXT_CHARS = int(os.environ.get("TTS_MAX_TEXT_CHARS", "2000"))

log.info("tts_model_loading", model=TTS_MODEL_NAME, gpu=TTS_USE_GPU)
tts = TTS(
    model_name=TTS_MODEL_NAME,
    progress_bar=False,
    gpu=TTS_USE_GPU,
)
log.info("tts_model_loaded", model=TTS_MODEL_NAME)


class SpeakRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=MAX_TEXT_CHARS)
    speaker: str = "p225"  # Default VCTK speaker


@app.post("/speak")
async def speak(
    request: SpeakRequest,
    key: ApiKey = Depends(require_api_key(scope="tts")),
):
    """Generate speech from text and return WAV audio bytes."""
    import soundfile as sf

    # Per-key rate limit.
    if not _TTS_BUCKET.take(key.key_id):
        log.warning("tts_rate_limited", key_id=key.key_id)
        tts_rate_limited_total.labels(key_id=key.key_id).inc()
        raise HTTPException(
            status_code=429,
            detail="rate limit exceeded",
            headers={"Retry-After": "1"},
        )

    # Reject control characters that espeak-ng chokes on (NUL, ESC etc).
    if any(ord(c) < 0x20 and c not in "\n\r\t" for c in request.text):
        raise HTTPException(status_code=400, detail="text contains control characters")

    start = time.monotonic()
    try:
        wav = tts.tts(text=request.text, speaker=request.speaker)
    except Exception as e:
        log.exception(
            "tts_synthesis_failed", error=str(e), text_len=len(request.text), key_id=key.key_id
        )
        tts_synthesis_total.labels(key_id=key.key_id, status="error").inc()
        raise HTTPException(status_code=500, detail=f"TTS synthesis failed: {e}") from e

    audio = np.array(wav, dtype=np.float32)

    buffer = io.BytesIO()
    sf.write(buffer, audio, tts.synthesizer.output_sample_rate, format="WAV")
    buffer.seek(0)

    latency_ms = int((time.monotonic() - start) * 1000)
    log.info(
        "tts_synthesis_ok",
        key_id=key.key_id,
        text_len=len(request.text),
        audio_samples=len(audio),
        sample_rate=tts.synthesizer.output_sample_rate,
        latency_ms=latency_ms,
    )
    tts_synthesis_latency_ms.labels(key_id=key.key_id).observe(latency_ms)
    tts_synthesis_total.labels(key_id=key.key_id, status="ok").inc()

    return StreamingResponse(
        buffer,
        media_type="audio/wav",
        headers={"Content-Disposition": "inline; filename=speech.wav"},
    )


@app.get("/health")
async def health():
    return {"status": "ok", "model": TTS_MODEL_NAME}
