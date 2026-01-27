# app/streaming/buffer.py
import numpy as np

class AudioBuffer:
    def __init__(self, sr=16000):
        self.sr = sr
        self.audio = np.array([], dtype=np.float32)

    def add(self, chunk: bytes):
        data = np.frombuffer(chunk, dtype=np.float32)
        self.audio = np.concatenate([self.audio, data])

    def get(self):
        return self.audio

    def clear(self):
        self.audio = np.array([], dtype=np.float32)

    def trim(self, seconds: float):
        samples = int(seconds * self.sr)
        if samples < len(self.audio):
            self.audio = self.audio[samples:]
        else:
            self.audio = np.array([], dtype=np.float32)
