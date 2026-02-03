# app/asr/stitcher.py
def stitch(prev: str, current: str) -> str:
    if not prev:
        return current

    prev_words = prev.split()
    cur_words = current.split()

    for k in range(3, 0, -1):
        if prev_words[-k:] == cur_words[:k]:
            return prev + " " + " ".join(cur_words[k:])

    return prev + " " + current
