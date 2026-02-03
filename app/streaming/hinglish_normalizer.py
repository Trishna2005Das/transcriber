# app/streaming/hinglish_normalizer.py
import re
import string

# Minimal but powerful Hinglish map
HINGLISH_MAP = {
    "है": "hai",
    "हैं": "hain",
    "क्या": "kya",
    "करो": "karo",
    "करे": "kare",
    "किया": "kiya",
    "हो": "ho",
    "हो गया": "ho gaya",
    "थोड़ा": "thoda",
    "कल": "kal",
    "प्लीस": "please",
    "लॉग": "logs",
    "चेक": "check",
    "फेल": "fail",
    "डिप्लॉयमेंट": "deployment",

    # NEW MAPPINGS
    "सर": "sir",
    "फॉलो": "follow",
    "अप": "up",
    "कर": "kar",
    "देना": "dena",
    "मीटिंग": "meeting",
    "लॉग्स": "logs",
}

def normalize_roman(text: str) -> str:
    """
    Phase-2 Step-9:
    Convert mixed / native script text into stable Roman Hinglish
    """

    if not text:
        return ""

    # 1️⃣ Replace known Hindi words first (safe replacements)
    for hi, roman in HINGLISH_MAP.items():
        text = text.replace(hi, roman)

    # 2️⃣ Remove remaining non-latin characters (fallback safety)
    text = re.sub(r"[^\x00-\x7F]+", "", text)

    # 3️⃣ Remove punctuation (NEW)
    text = text.translate(str.maketrans('', '', string.punctuation))

    # 4️⃣ Cleanup spacing
    text = re.sub(r"\s+", " ", text).strip()

    return text.lower()
