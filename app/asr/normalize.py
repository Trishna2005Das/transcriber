
# app/asr/normalize.py
import re

PHRASE_MAP = {
    "are sir": "arre sir",
    "department fail": "deployment fail",
    "for fail ho": "fail ho",
    "unting ke baad": "meeting ke baad",
    "lock check": "logs check",
    "log check": "logs check",
    "follow up": "follow-up",
}

def normalize(text):
    if not text:
        return ""

    t = text.lower()

    for bad, good in PHRASE_MAP.items():
        t = re.sub(rf"\b{re.escape(bad)}\b", good, t)

    # punctuation softening
    t = re.sub(r"[.]", " ", t)
    t = re.sub(r"[?]", " ? ", t)
    t = re.sub(r"\s+", " ", t)

    return t.strip()

