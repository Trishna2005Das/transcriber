from fastapi import WebSocket
import numpy as np
import librosa

from app.asr.model import transcribe
from app.asr.romanizer import enforce_roman
from app.asr.bias import apply_bias
from app.asr.stitcher import stitch

async def stream_handler(ws: WebSocket):
    await ws.accept()
    buffer_text = ""

    while True:
        data = await ws.receive_bytes()

        audio = np.frombuffer(data, dtype=np.float32)
        audio = librosa.resample(audio, orig_sr=48000, target_sr=16000)

        raw = transcribe(audio)
        roman = enforce_roman(raw)
        biased = apply_bias(roman)

        buffer_text = stitch(buffer_text, biased)
        await ws.send_text(buffer_text)
