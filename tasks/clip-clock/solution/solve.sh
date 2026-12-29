#!/bin/bash
set -eu
cat > /app/transcribe.py <<'PY'
"""Send only contiguous, non-repeated audio to the local recognizer."""
from captions import render, windows


def _runs(frames, origin):
    decoded_end = accepted_end = origin
    data = bytearray()
    for frame in frames:
        pts = decoded_end if frame.pts is None else frame.pts
        decoded_end = pts + len(frame.pcm) // 2
        # Decoder continuation and already emitted audio have different clocks.
        if not frame.pcm or decoded_end <= accepted_end:
            continue
        if data and pts > accepted_end:
            yield accepted_end - len(data) // 2, data
            data = bytearray()
        skip = max(0, accepted_end - pts)
        data.extend(memoryview(frame.pcm)[2 * skip:])
        accepted_end = decoded_end
    if data:
        yield accepted_end - len(data) // 2, data


def transcribe(frames, pauses, recognize, fmt, *, origin=0):
    heard = []
    for base, pcm in _runs(frames, origin):
        for first, stop in windows(base, base + len(pcm) // 2, pauses, fmt):
            view = memoryview(pcm)[2 * (first - base):2 * (stop - base)]
            text = recognize(bytes(view)).strip()
            if text:
                heard.append((first, stop, text))
    return render(heard, pauses, fmt, origin)
PY
