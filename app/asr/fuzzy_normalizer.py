# app/asr/fuzzy_normalizer.py
"""
Fuzzy text normalization for Hinglish ASR output.
Uses rapidfuzz for fuzzy matching and statistical word-split detection.
"""

from rapidfuzz import fuzz, process
import re

# ============== ENGLISH SAFE LIST ==============
# Common English words that must NEVER be fuzzy-corrected
# to Hinglish. Prevents "how"→"ho", "are"→"arre", etc.
ENGLISH_SAFE = {
    # Greetings / basics
    "hello", "hi", "hey", "bye", "yes", "no", "ok", "okay",
    "please", "thanks", "thank", "sorry", "sure", "right",
    # Pronouns / articles / prepositions
    "i", "you", "he", "she", "it", "we", "they", "me", "my",
    "your", "his", "her", "our", "their", "its", "us", "them",
    "a", "an", "the", "is", "am", "are", "was", "were", "be",
    "in", "on", "at", "to", "for", "of", "with", "by", "from",
    "up", "out", "if", "or", "and", "but", "not", "so", "as",
    # Question words
    "how", "what", "when", "where", "who", "why", "which",
    # Common verbs
    "do", "did", "does", "have", "has", "had", "will", "would",
    "can", "could", "shall", "should", "may", "might", "must",
    "go", "get", "got", "make", "take", "come", "see", "know",
    "say", "said", "tell", "told", "give", "want", "need",
    "think", "like", "just", "also", "very", "much", "here",
    "there", "now", "then", "about", "after", "before",
    # Common nouns / adjectives
    "name", "good", "bad", "new", "old", "big", "small",
    "first", "last", "next", "day", "time", "work", "home",
    "all", "some", "any", "many", "more", "most", "other",
    "same", "different", "only", "even", "still", "already",
}

# ============== HINGLISH VOCABULARY ==============
# Common Hinglish words (romanized Hindi + English)
# This vocabulary is used for fuzzy matching
HINGLISH_VOCAB = {
    # Common verbs
    "hota", "hote", "hoti", "ho", "hai", "hain", "tha", "the", "thi",
    "karta", "karte", "karti", "kar", "karo", "karna", "karke",
    "sakta", "sakte", "sakti", "sak",
    "chahta", "chahte", "chahti", "chahiye",
    "lagta", "lagte", "lagti", "lage", "laga", "lagega",
    "bolta", "bolte", "bolti", "bol", "bolo",
    "deta", "dete", "deti", "de", "do", "dena", "denge",
    "leta", "lete", "leti", "le", "lo", "lena", "lenge",
    "aata", "aate", "aati", "aa", "aao", "aana", "aayega",
    "jaata", "jaate", "jaati", "ja", "jao", "jaana", "jayega",
    "rehta", "rehte", "rehti", "reh", "raho", "rehna",
    "milta", "milte", "milti", "mil", "milo", "milna", "milega",
    "samajhta", "samajhte", "samajhti", "samajh", "samjho",
    "dekhta", "dekhte", "dekhti", "dekh", "dekho", "dekhna",
    "sunta", "sunte", "sunti", "sun", "suno", "sunna",
    "likhta", "likhte", "likhti", "likh", "likho", "likhna",
    "padta", "padte", "padti", "padh", "padho", "padhna",
    
    # Common pronouns/nouns
    "aap", "tum", "main", "hum", "yeh", "woh", "kya", "kaun", "kab", "kahan",
    "kaise", "kyun", "kyon", "kitna", "kitne", "kitni",
    "kuch", "bahut", "thoda", "zyada", "kam", "aur", "bhi", "sirf",
    
    # Common words
    "accha", "theek", "sahi", "galat", "baat", "kaam", "time", "din", "raat",
    "kal", "aaj", "abhi", "baad", "pehle", "phir", "fir", "toh", "to",
    "lekin", "magar", "par", "ke", "ki", "ka", "ko", "se", "mein", "pe",
    "liye", "wala", "wali", "wale", "waala", "waali", "waale",
    
    # Common phrases/fillers
    "arre", "haan", "nahi", "nahin", "ji", "ok", "okay", "please", "thanks",
    "sorry", "hello", "hi", "bye", "sir", "madam", "bhai", "yaar",
    
    # Domain-specific (meetings, tech)
    "meeting", "call", "email", "message", "update", "status", "issue",
    "problem", "solution", "project", "deadline", "priority", "urgent",
    "deployment", "production", "staging", "testing", "debug", "logs",
    "server", "database", "client", "customer", "team", "manager",
    "chocolate", "price", "budget", "cost", "payment", "invoice",
    
    # Names (common Indian names)
    "samuel", "rahul", "amit", "priya", "neha", "vikram", "arun", "sanjay",
    "chota", "chhota", "doremon",
}

# Words that commonly get split by ASR
COMPOUND_WORDS = {
    ("lock", "check"): "logs check",
    ("log", "check"): "logs check",
    ("llow", "check"): "logs check",
    ("sak", "te"): "sakte",
    ("ho", "te"): "hote", 
    ("kar", "te"): "karte",
    ("lag", "e"): "lage",
    ("lag", "ta"): "lagta",
    ("bol", "te"): "bolte",
    ("de", "te"): "dete",
    ("le", "te"): "lete",
    ("aa", "te"): "aate",
    ("ja", "te"): "jaate",
    ("reh", "te"): "rehte",
    ("mil", "te"): "milte",
    ("dekh", "te"): "dekhte",
    ("sun", "te"): "sunte",
    ("samajh", "te"): "samajhte",
    ("ho", "ta"): "hota",
    ("kar", "ta"): "karta",
    ("bol", "ta"): "bolta",
    ("de", "ta"): "deta",
    ("le", "ta"): "leta",
    ("aa", "ta"): "aata",
    ("ja", "ta"): "jaata",
    ("reh", "ta"): "rehta",
    ("mil", "ta"): "milta",
    ("dekh", "ta"): "dekhta",
    ("cha", "hiye"): "chahiye",
    ("ho", "ga"): "hoga",
    ("kar", "na"): "karna",
    ("de", "na"): "dena",
    ("le", "na"): "lena",
    ("aa", "na"): "aana",
    ("ja", "na"): "jaana",
    ("ja", "na"): "jaana",
}

# Domain-specific phrase corrections
# Handles multi-word contextual replacements
PHRASE_CORRECTIONS = {
    "unke": "meeting ke",
    "unke baad": "meeting ke baad",
    "unting ke baad": "meeting ke baad",
    "deployment 4 fail": "deployment fail",
    "deployment for fail": "deployment fail",
    "department fail": "deployment fail",
    "for fail ho": "fail ho",
    "follow up": "follow-up",
    "are sir": "arre sir",
    "chahta bhai": "chota bhai",
    "chata bhai": "chota bhai",
}


# Minimum fuzzy match score (0-100)
FUZZY_THRESHOLD = 80


def fix_word_splits(text: str) -> str:
    """
    Fix words that were incorrectly split by ASR.
    Uses a dictionary of known compound words.
    """
    words = text.split()
    result = []
    i = 0
    
    while i < len(words):
        if i < len(words) - 1:
            # Check if current + next word form a compound
            pair = (words[i].lower(), words[i + 1].lower())
            if pair in COMPOUND_WORDS:
                result.append(COMPOUND_WORDS[pair])
                i += 2
                continue
        
        result.append(words[i])
        i += 1
    
    return " ".join(result)


def fuzzy_correct(text: str, threshold: int = FUZZY_THRESHOLD) -> str:
    """
    Apply fuzzy matching to correct misspelled words.
    Only corrects words that are close matches to known vocabulary.
    """
    words = text.split()
    corrected = []
    
    for word in words:
        word_lower = word.lower()
        
        # Skip if already in vocabulary or is a number
        if word_lower in HINGLISH_VOCAB or word_lower.isdigit():
            corrected.append(word)
            continue
        
        # Skip common English words — never fuzzy-correct these
        if word_lower in ENGLISH_SAFE:
            corrected.append(word)
            continue
        
        # Skip very short words (likely correct)
        if len(word_lower) <= 2:
            corrected.append(word)
            continue
        
        # Find best fuzzy match
        match = process.extractOne(
            word_lower,
            HINGLISH_VOCAB,
            scorer=fuzz.ratio
        )
        
        if match and match[1] >= threshold:
            # Use the corrected word
            corrected.append(match[0])
        else:
            # Keep original if no good match
            corrected.append(word)
    
    return " ".join(corrected)


def apply_phrase_corrections(text: str) -> str:
    """
    Apply domain-specific phrase replacements.
    Uses regex to ensure exact whole-phrase matching.
    """
    t = text
    for bad, good in PHRASE_CORRECTIONS.items():
        # Use regex with word boundaries to avoid partial matches
        # e.g. "shunke" should not match "unke"
        t = re.sub(rf"\b{re.escape(bad)}\b", good, t)
    return t


def normalize_text(text: str) -> str:
    """
    Main entry point for text normalization.
    Applies all normalization steps in order.
    """
    if not text:
        return ""
    
    # Step 1: Basic cleanup
    result = text.lower()
    result = re.sub(r'[.,!?;:\'\\"(){}\\[\\]]', '', result)
    result = re.sub(r'\s+', ' ', result).strip()
    
    # Step 2: Fix split words
    result = fix_word_splits(result)
    
    # Step 3: Fuzzy correct misspellings
    result = fuzzy_correct(result)
    
    # Step 4: Phrase corrections (Domain Specific)
    result = apply_phrase_corrections(result)
    
    return result
