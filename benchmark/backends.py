"""Pluggable ASR backends for the benchmark harness.

Each backend implements::

    class Backend:
        name: str
        def available(self) -> bool: ...      # gate on env / installed model
        def transcribe(self, path: str) -> str: ...

The CLI runner enumerates `BACKENDS`, filters to those declared with
`--backends`, and skips any whose `available()` returns False with a
warning (so missing API keys don't bring the whole run down).
"""

from __future__ import annotations

import os
import time
from abc import ABC, abstractmethod
from pathlib import Path


class Backend(ABC):
    name: str

    @abstractmethod
    def available(self) -> bool: ...

    @abstractmethod
    def transcribe(self, audio_path: str) -> str: ...


class LocalBackend(Backend):
    """faster-whisper with the project's fine-tuned whisper-hinglish-ct2 weights."""

    name = "local"

    def available(self) -> bool:
        return Path(
            os.environ.get("WHISPER_MODEL_DIR", "whisper-hinglish-ct2")
        ).is_dir()

    def transcribe(self, audio_path: str) -> str:
        # Lazy import — the [bench] extra does NOT pull faster-whisper to keep
        # the harness usable from a thin install for hitting hosted APIs only.
        import librosa

        from app.asr.model import transcribe as model_transcribe

        audio, _ = librosa.load(audio_path, sr=16000)
        return model_transcribe(audio)


class WhisperLargeV3Backend(Backend):
    """faster-whisper with the upstream openai/whisper-large-v3 baseline."""

    name = "whisper-large-v3"

    def available(self) -> bool:
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            return False
        return True

    def transcribe(self, audio_path: str) -> str:
        from faster_whisper import WhisperModel

        # Cache on the instance so we don't reload per-sample.
        if not hasattr(self, "_model"):
            device = os.environ.get("BENCH_WHISPER_DEVICE", "cuda")
            compute_type = os.environ.get("BENCH_WHISPER_COMPUTE", "int8_float16")
            self._model = WhisperModel(
                "large-v3", device=device, compute_type=compute_type
            )
        segments, _ = self._model.transcribe(
            audio_path,
            beam_size=1,
            vad_filter=True,
            temperature=0.0,
            condition_on_previous_text=False,
        )
        return " ".join(seg.text.strip() for seg in segments)


class SarvamBackend(Backend):
    """Sarvam saarika-v2 hosted ASR. Requires ``SARVAM_API_KEY``."""

    name = "sarvam"
    ENDPOINT = "https://api.sarvam.ai/speech-to-text"

    def available(self) -> bool:
        return bool(os.environ.get("SARVAM_API_KEY"))

    def transcribe(self, audio_path: str) -> str:
        import httpx

        headers = {"API-Subscription-Key": os.environ["SARVAM_API_KEY"]}
        with open(audio_path, "rb") as f:
            files = {"file": (Path(audio_path).name, f, "audio/wav")}
            data = {
                "language_code": os.environ.get("SARVAM_LANGUAGE", "hi-IN"),
                "model": os.environ.get("SARVAM_MODEL", "saarika:v2"),
            }
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(self.ENDPOINT, headers=headers, files=files, data=data)
                resp.raise_for_status()
                payload = resp.json()
        return payload.get("transcript", "")


class DeepgramBackend(Backend):
    """Deepgram Nova-3 (or whatever ``DEEPGRAM_MODEL`` points at).

    Requires ``DEEPGRAM_API_KEY``.
    """

    name = "deepgram"
    ENDPOINT = "https://api.deepgram.com/v1/listen"

    def available(self) -> bool:
        return bool(os.environ.get("DEEPGRAM_API_KEY"))

    def transcribe(self, audio_path: str) -> str:
        import httpx

        headers = {
            "Authorization": f"Token {os.environ['DEEPGRAM_API_KEY']}",
            "Content-Type": "audio/wav",
        }
        params = {
            "model": os.environ.get("DEEPGRAM_MODEL", "nova-3-general"),
            "language": os.environ.get("DEEPGRAM_LANGUAGE", "hi"),
            "punctuate": "false",
            "smart_format": "false",
        }
        with open(audio_path, "rb") as f:
            body = f.read()
        with httpx.Client(timeout=60.0) as client:
            resp = client.post(self.ENDPOINT, headers=headers, params=params, content=body)
            resp.raise_for_status()
            payload = resp.json()
        try:
            return payload["results"]["channels"][0]["alternatives"][0]["transcript"]
        except (KeyError, IndexError):
            return ""


BACKENDS: dict[str, type[Backend]] = {
    LocalBackend.name: LocalBackend,
    WhisperLargeV3Backend.name: WhisperLargeV3Backend,
    SarvamBackend.name: SarvamBackend,
    DeepgramBackend.name: DeepgramBackend,
}


def timed_transcribe(backend: Backend, audio_path: str) -> tuple[str, float]:
    """Run a backend and return (text, latency_seconds)."""
    start = time.monotonic()
    text = backend.transcribe(audio_path)
    return text, time.monotonic() - start
