# app/asr/romanizer.py
import re
from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate


DEVANAGARI_RANGE = re.compile(r"[\u0900-\u097F]+")

def enforce_roman(text: str) -> str:
    if DEVANAGARI_RANGE.search(text):
        text = transliterate(text, sanscript.DEVANAGARI, sanscript.HK)
    return text.lower()

