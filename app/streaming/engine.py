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
        word = re.sub(r'[.,!?;:\'"(){}[\]]', '', word)
        word = word.lower().strip()
        return word
    
    def process(self, audio: np.ndarray, is_final=False):
        audio_duration = len(audio) / 16000
        
        if audio_duration < 3.0:
            return {
                "committed": "",
                "unstable": "",
                "cut_time": self.last_committed_end_time
            }

        energy = np.sqrt(np.mean(audio ** 2))
        if energy < 0.005:
            return {
                "committed": "",
                "unstable": "[silence]",
                "cut_time": self.last_committed_end_time
            }
        
        prompt = self._build_prompt()
        
        segments, _ = self.model.transcribe(
            audio,
            beam_size=1,
            vad_filter=True,
            temperature=0.0,
            suppress_tokens=[-1],
            condition_on_previous_text=False,
            word_timestamps=True,
            initial_prompt=prompt,
            vad_parameters=dict(
                min_silence_duration_ms=700,
                speech_pad_ms=400
            )
        )

        all_words = []
        for seg in segments:
            if hasattr(seg, 'words') and seg.words:
                for w in seg.words:
                    token = self._clean_word(w.word)
                    if token:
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

        # ✅ ONLY MONOTONIC FILTER - No history dedup
        new_words = [w for w in all_words if w["start"] >= self.last_committed_end_time]
        
        if not new_words:
            return {
                "committed": "",
                "unstable": "",
                "cut_time": self.last_committed_end_time
            }

        # ✅ ONLY CONSECUTIVE DEDUP - No history-based blocking
        deduped = []
        for w in new_words:
            if not deduped or deduped[-1]["text"] != w["text"]:
                deduped.append(w)
        
        # ✅ Simple commit: keep last 2 words unstable
        if len(deduped) > 2:
            to_commit = deduped[:-2]
            unstable = deduped[-2:]
        else:
            to_commit = []
            unstable = deduped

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
    
    def finalize(self):
        return self.full_transcript