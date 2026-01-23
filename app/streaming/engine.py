# app/streaming/engine.py

class StreamingEngine:
    def __init__(self, model):
        # Shared model (do NOT load here)
        self.model = model

        # Per-user state (empty for now)
        self.committed_words = []
        self.prompt_context = ""

    def process(self, audio):
        """
        STEP 4:
        - Run a single-pass ASR on the full buffer
        - No streaming, no trimming, no silence logic yet
        """

        # Guard: need some audio
        if len(audio) < 16000:
            return {
                "committed": "",
                "unstable": ""
            }, 0.0

        segments, _ = self.model.transcribe(
            audio,
            temperature=0.0
        )

        text = " ".join(seg.text.strip() for seg in segments)

        return {
            "committed": text,
            "unstable": ""
        }, 0.0
