import numpy as np
import sounddevice as sd
from TTS.api import TTS

# Load model ONCE (important)
tts = TTS(
    model_name="tts_models/en/vctk/vits",
    progress_bar=False,
    gpu=False
)

def speak_text_realtime(text: str):
    # Generate waveform in memory
    wav = tts.tts(text)

    # Convert to numpy array
    audio = np.array(wav)

    # Play audio through laptop speaker
    sd.play(audio, samplerate=tts.synthesizer.output_sample_rate)
    sd.wait()
