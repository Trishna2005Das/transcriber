# app/streaming/engine.py
import numpy as np
import re

class StreamingEngine:
    def __init__(self, model):
        self.model = model
        self.committed_words = []
        self.last_committed_end_time = 0.0
        self.full_transcript = ""
    
    def _build_prompt(self):
        """Last 8 words as context"""
        if not self.committed_words:
            return None
        recent = self.committed_words[-8:]
        return " ".join(w["text"] for w in recent)
    
    def _clean_word(self, word: str) -> str:
        """Remove punctuation and normalize"""
        # Strip ALL punctuation
        word = re.sub(r'[.,!?;:\'"(){}[\]]', '', word)
        # Lowercase and strip whitespace
        word = word.lower().strip()
        return word
    
    def process(self, audio: np.ndarray):
        audio_duration = len(audio) / 16000
        
        if audio_duration < 3.0:
            return {
                "committed": "",
                "unstable": "",
                "cut_time": self.last_committed_end_time
            }

        # Silence gate
        energy = np.sqrt(np.mean(audio ** 2))
        if energy < 0.005:
            return {
                "committed": "",
                "unstable": "[silence]",
                "cut_time": self.last_committed_end_time
            }
        
        # ASR - MATCH BATCH EXACTLY
        prompt = self._build_prompt()
        
        segments, _ = self.model.transcribe(
            audio,
            beam_size=1,
            vad_filter=True,  # ✅ ENABLE like batch
            temperature=0.0,
            suppress_tokens=[-1],
            condition_on_previous_text=False,
            word_timestamps=True,
            initial_prompt=prompt,
            # ✅ ADD THESE FROM BATCH
            vad_parameters=dict(
                min_silence_duration_ms=700,  # Higher = less chopping
                speech_pad_ms=400  # More padding = better context
            )
        )

        # Collect words - CLEAN punctuation
        all_words = []
        for seg in segments:
            if hasattr(seg, 'words') and seg.words:
                for w in seg.words:
                    token = self._clean_word(w.word)
                    if token:  # Only if not empty after cleaning
                        all_words.append({
                            "text": token,
                            "start": w.start,
                            "end": w.end
                        })

        if not all_words:
            return {
                "committed": "",
                "unstable": "",
                "cut_time": self.last_committed_end_time
            }

        # MONOTONIC FILTER
        new_words = [w for w in all_words if w["start"] >= self.last_committed_end_time]
        
        if not new_words:
            return {
                "committed": "",
                "unstable": "",
                "cut_time": self.last_committed_end_time
            }

        # DEDUP consecutive
        deduped = []
        for w in new_words:
            if not deduped or deduped[-1]["text"] != w["text"]:
                deduped.append(w)
        
        new_words = deduped

        # Keep last 2 words unstable
        if len(new_words) > 2:
            to_commit = new_words[:-2]
            unstable = new_words[-2:]
        else:
            to_commit = []
            unstable = new_words

        # UPDATE STATE
        committed_text = ""
        if to_commit:
            self.committed_words.extend(to_commit)
            self.last_committed_end_time = to_commit[-1]["end"]
            committed_text = " ".join(w["text"] for w in to_commit)
            self.full_transcript = (self.full_transcript + " " + committed_text).strip()

        unstable_text = " ".join(w["text"] for w in unstable)

        return {
            "committed": committed_text,
            "unstable": unstable_text,
            "cut_time": self.last_committed_end_time
        }