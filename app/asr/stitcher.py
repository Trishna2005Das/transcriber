def stitch(prev: str, current: str) -> str:
    if not prev:
        return current
    overlap = prev.split()[-3:]
    cur_words = current.split()

    if cur_words[:3] == overlap:
        return prev + " " + " ".join(cur_words[3:])
    return prev + " " + current
