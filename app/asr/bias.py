BIAS_MAP = {
    "array": "arre",
    "hey": "haan",
    "their": "thoda",
}

def apply_bias(text: str) -> str:
    words = text.split()
    return " ".join(BIAS_MAP.get(w.lower(), w) for w in words)
