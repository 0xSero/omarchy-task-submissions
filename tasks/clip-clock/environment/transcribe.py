"""Boundary between the local decoder, voice model and subtitle formatter."""
from captions import render, windows


def transcribe(frames, pauses, recognize, fmt, *, origin=0):
    pcm = b"".join(frame.pcm for frame in frames)
    heard = []
    for first, stop in windows(origin, origin + len(pcm) // 2, pauses, fmt):
        start = 2 * (first - origin)
        text = recognize(pcm[start:start + 2 * (stop - first)]).strip()
        if text:
            heard.append((first, stop, text))
    return render(heard, pauses, fmt, origin)
