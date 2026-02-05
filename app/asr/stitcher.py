# app/asr/stitcher.py
def stitch(prev: str, current: str) -> str:
    """
    Merge prev and current transcripts.
    
    Key insight: In batch mode, each transcription re-processes the ENTIRE buffer.
    So if buffer grows, `current` will start from the same point but extend further.
    We need to detect when `current` is an extension of `prev`.
    """
    if not prev:
        return current
    if not current:
        return prev

    prev_words = prev.split()
    cur_words = current.split()
    prev_text = " ".join(prev_words)
    cur_text = " ".join(cur_words)
    
    # Case 1: current is exactly the same or shorter (no new content)
    if cur_text == prev_text or prev_text.startswith(cur_text):
        return prev
    
    # Case 2: current extends prev (most common case in growing buffer)
    # e.g., prev="hi mera naam" cur="hi mera naam samuel hai"
    if cur_text.startswith(prev_text):
        return current  # Just use current, it's the full extended version
    
    # Case 3: Find where prev appears in current (might not be at start due to VAD/timing)
    # Search for largest common prefix between prev and beginning of current
    best_match_len = 0
    for i in range(min(len(prev_words), len(cur_words)), 0, -1):
        if prev_words[:i] == cur_words[:i]:
            best_match_len = i
            break
    
    if best_match_len > 0:
        # They share a common start, current extends it
        if len(cur_words) > len(prev_words):
            return current  # Current is longer, use it
        return prev  # Prev is longer, keep it
    
    # Case 4: Check for suffix-prefix overlap (traditional stitch)
    # prev ends with X and current starts with X
    for k in range(min(len(prev_words), len(cur_words)), 0, -1):
        if prev_words[-k:] == cur_words[:k]:
            new_words = cur_words[k:]
            if new_words:
                return prev + " " + " ".join(new_words)
            return prev
    
    # Case 5: Check if current is entirely contained in prev
    if cur_text in prev_text:
        return prev
    
    # Case 6: No overlap detected - this might indicate buffer reset or major change
    # Append cautiously
    return prev + " " + current
