# app/streaming/engine.py
import numpy as np
from .hinglish_normalizer import normalize_roman

class StreamingEngine:
    def __init__(self, model):
        self.model = model

        # Memory state
        self.committed_words = []
        self.prompt_context = "Conversation so far (do not repeat): "
        self.prompt_context = "Conversation so far (do not repeat): "
    
    def _update_prompt(self, committed_words):
        """
        Keep last ~20 words as context memory
        """
        if not committed_words:
            return
        
        self.committed_words.extend(committed_words)

        # Keep last 20 words only
        self.committed_words = self.committed_words[-20:]
        
        # 🔒 CONTEXT AS STYLE, NOT SENTENCE
        self.prompt_context = (
            "Conversation so far (do not repeat): "
            + " ".join(self.committed_words)
        )

    def process(self, audio: np.ndarray):
        """
        Phase-2 Step-8.3:
        - Fix semantic looping
        - Remove forced language
        - Bias-style prompt
        """

        if len(audio) < 16000:
            return {
                "committed": "",
                "unstable": "",
                "cut_time": 0.0
            }, 0.0

        # 🔥 PROMPT MEMORY INJECTION
        segments, _ = self.model.transcribe(
            audio,
            temperature=0.0,
            # language="en",           # ❌ REMOVED to prevent semantic loops
            task="transcribe",
            word_timestamps=True,
            initial_prompt=self.prompt_context,  # 🧠 MEMORY
            suppress_tokens=[-1],      # 🛑 PREVENT ECHO
            repetition_penalty=1.02,   # 🛑 LOWER COMPARED TO 1.1
            condition_on_previous_text=False
        )

        words = []
        for seg in segments:
            for w in seg.words:
                token = w.word.strip()
                if token:
                    words.append({
                        "text": token,
                        "end": w.end
                    })

        if not words:
            return {
                "committed": "",
                "unstable": "",
                "cut_time": 0.0
            }, 0.0

        UNSTABLE_TAIL = 4

        if len(words) <= UNSTABLE_TAIL:
            committed = []
            unstable = words
        else:
            committed = words[:-UNSTABLE_TAIL]
            unstable = words[-UNSTABLE_TAIL:]

        unstable_text = " ".join(w["text"] for w in unstable)

        # 🔒 SAFE CUT TIME
        if committed:
            cut_time = committed[-1]["end"]
        else:
            cut_time = 0.0

        # 🧠 DEDUPLICATION: only commit NEW words & dedupe consecutive
        # --- GLOBAL DEDUP AGAINST HISTORY ---
        committed_plain = []
        last_global = self.committed_words[-1] if self.committed_words else None

        for w in committed:
            token = normalize_roman(w["text"])

            # 1️⃣ skip if same as last globally committed word
            if token == last_global:
                continue

            committed_plain.append(token)
            last_global = token

        # 🔒 UPDATE MEMORY ONLY WITH NEW WORDS
        if committed_plain:
            self._update_prompt(committed_plain)

        committed_text = " ".join(committed_plain)
        # Unstable also needs normalization as per display requirement, though prompt update uses committed.
        # User requested: committed_text joined from plain, unstable normalized.
        unstable_text = normalize_roman(" ".join(w["text"] for w in unstable))

        return {
            "committed": committed_text,
            "unstable": unstable_text,
            "cut_time": cut_time
        }, 0.0
