# app/streaming/engine.py
import numpy as np
from .hinglish_normalizer import normalize_roman

class StreamingEngine:
    def __init__(self, model):
        self.model = model
        self.committed_words = []
        self.last_committed_end_time = 0.0
        self.full_transcript = ""
        self.decode_count = 0  # Track number of decodes
    
    def _build_prompt(self):
        """Last 10 words as context"""
        if not self.committed_words:
            return None
        recent = self.committed_words[-10:]
        return " ".join(w["text"] for w in recent)
    
    def process(self, audio: np.ndarray):
        audio_duration = len(audio) / 16000
        
        if audio_duration < 2.5:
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

        self.decode_count += 1
        
        # ASR with fine-tuned model
        prompt = self._build_prompt()
        
        segments, _ = self.model.transcribe(
            audio,
            beam_size=1,
            temperature=0.0,
            word_timestamps=True,
            initial_prompt=prompt,
            condition_on_previous_text=False,
            vad_filter=True,
            vad_parameters=dict(
                min_silence_duration_ms=500,
                speech_pad_ms=200
            )
        )

        # Collect words
        all_words = []
        for seg in segments:
            if hasattr(seg, 'words') and seg.words:
                for w in seg.words:
                    if w.word.strip():
                        all_words.append({
                            "text": normalize_roman(w.word.strip()),
                            "start": w.start,
                            "end": w.end
                        })

        if not all_words:
            return {
                "committed": "",
                "unstable": "",
                "cut_time": self.last_committed_end_time
            }

        # MONOTONIC FILTER: Only new words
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

        # ✅ SIMPLIFIED COMMIT STRATEGY
        commit_boundary = -1
        
        # Find last significant pause (> 0.5s)
        for i in range(len(new_words) - 1, 0, -1):  # Search backwards
            gap = new_words[i]["start"] - new_words[i-1]["end"]
            if gap > 0.5:
                commit_boundary = i - 1
                break
        
        # Fallback: Always keep last 3 words unstable
        if commit_boundary == -1 and len(new_words) > 3:
            commit_boundary = len(new_words) - 4
        
        # Force progress every 5 decodes if stuck
        if commit_boundary == -1 and self.decode_count % 5 == 0 and len(new_words) > 1:
            commit_boundary = len(new_words) - 2
            print(f"⚠️ Forcing commit to prevent stall")
        
        # Split
        if commit_boundary >= 0:
            to_commit = new_words[:commit_boundary + 1]
            unstable = new_words[commit_boundary + 1:]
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
            self.decode_count = 0  # Reset counter after successful commit

        unstable_text = " ".join(w["text"] for w in unstable)

        return {
            "committed": committed_text,
            "unstable": unstable_text,
            "cut_time": self.last_committed_end_time
        }