"""Unchanged chunk and display policy. All sample intervals are half-open."""
from fractions import Fraction
import textwrap
from typing import NamedTuple


RATE = 16_000


class Frame(NamedTuple):
    pts: int | None
    pcm: bytes


def windows(first, stop, pauses, fmt):
    """Partition one continuous run. Keep quiet samples for the recognizer."""
    target = (15 if fmt == "txt" else 6) * RATE
    ceiling = 30 * RATE
    cuts = [(max(first, a) + min(stop, b)) // 2 for a, b in pauses
            if a < stop and b > first]
    while first < stop:
        end = stop
        if stop - first > target:
            nearby = [t for t in cuts if first < t <= first + target]
            later = [t for t in cuts if first + target < t <= first + ceiling]
            if nearby:
                end = nearby[-1]
            elif later:
                end = later[0]
            else:
                end = min(stop, first + ceiling)
        yield first, end
        first = end


def _trim(a, b, pauses):
    # Only shorten the displayed interval. A wholly quiet window may contain speech.
    for lo, hi in pauses:
        if lo <= a < hi < b:
            a = hi
        if a < lo < b <= hi:
            b = lo
    return a, b


def _stamp(tick, fmt):
    milliseconds = round(Fraction(1000 * tick, RATE))
    minutes, tail = divmod(milliseconds, 60_000)
    seconds, fraction = divmod(tail, 1000)
    mark = "," if fmt == "srt" else "."
    return f"{minutes // 60:02}:{minutes % 60:02}:{seconds:02}{mark}{fraction:03}"


def render(heard, pauses, fmt, origin=0):
    """Render absolute (first, stop, text) triples on the video's clock."""
    if not heard:
        raise ValueError("No speech found")
    if fmt == "txt":
        return textwrap.fill(" ".join(t for _, _, t in heard), width=100) + "\n"
    blocks = ["WEBVTT"] if fmt == "vtt" else []
    for first, stop, text in heard:
        first, stop = _trim(first, stop, pauses)
        lines = textwrap.wrap(text, width=42)
        total = sum(map(len, lines))
        used = 0
        start = _stamp(first - origin, fmt)
        for pos in range(0, len(lines), 2):
            pair = lines[pos:pos + 2]
            used += sum(map(len, pair))
            limit = first - origin + Fraction((stop - first) * used, total)
            end = _stamp(limit, fmt)
            label = f"{len(blocks) + 1}\n" if fmt == "srt" else ""
            blocks.append(label + f"{start} --> {end}\n" + "\n".join(pair))
            start = end
    return "\n\n".join(blocks) + "\n"
