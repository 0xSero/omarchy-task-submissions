"""Replay the desktop against the two returned modules. No model or display."""
from dataclasses import replace
from fractions import Fraction
from math import ceil, floor
from random import Random
import sys

sys.path.insert(0, "/app")
from desktop import Box, Layer, View
from panel import Panel


def raster(view, box, edge=1):
    """Inclusive device pixel bounds, computed independently of the submission."""
    step = Fraction(view.scale120, 120)
    return (floor(box.x * step) - edge, floor(box.y * step) - edge,
            ceil((box.x + box.w) * step) - 1 + edge,
            ceil((box.y + box.h) * step) - 1 + edge)


def intersection(a, b):
    x, y = max(a[0], b[0]), max(a[1], b[1])
    u, v = min(a[2], b[2]), min(a[3], b[3])
    if x <= u and y <= v:
        return x, y, u, v


def choices(view):
    src = raster(view, view.region, 0)
    rows = {b: raster(view, b) for b in view.bars()}
    notes = {n: raster(view, n) for n in view.badges()}
    scores = {}
    for bar, strip in rows.items():
        outside = intersection(src, strip) is None
        scores[Layer(bar)] = (outside, False)
        for note, ink in notes.items():
            if not intersection(ink, src) and not intersection(ink, strip):
                scores[Layer(bar, note)] = (outside, True)
    best = max(scores.values())
    return {pair for pair, score in scores.items() if score == best}, best[0]


class Display:
    """Queueing alone cannot affect a sample, even on a failed read."""

    def __init__(self):
        self.front = self.next = Layer()
        self.events = []
        self.samples = []
        self.error = None

    def queue(self, overlay):
        self.next = overlay

    def present(self):
        self.front = self.next
        self.events.append(self.front)

    def read(self):
        token = object()
        self.samples.append((self.front, token))
        if self.error is not None:
            raise self.error
        return token


def check_clicks(panel, view, live):
    buttons = list(view.buttons(live.bar))
    for name, b in buttons:
        for x, y in ((b.x, b.y), (b.x + b.w - 1, b.y + b.h - 1),
                     (b.x + b.w // 2, b.y + b.h // 2)):
            assert panel.hit(x, y) == name, ("wrong button", name, x, y)
        for x, y in ((b.x - 1, b.y), (b.x + b.w, b.y), (b.x, b.y - 1), (b.x, b.y + b.h)):
            assert panel.hit(x, y) is None, ("edge or gap takes input", x, y)
    # An invisible button at the previous dock is also a bug.
    points = {(view.region.x, view.region.y)}
    for dock in view.bars() + view.badges():
        points.add((dock.x + dock.w // 2, dock.y + dock.h // 2))
    for x, y in points:
        target = next((n for n, b in buttons if b.contains(x, y)), None)
        assert panel.hit(x, y) == target, ("ghost hit", x, y, target)


def check_grab(panel, port, view, live, clear, fail):
    port.events.clear()
    port.samples.clear()
    port.error = OSError("display temporarily unavailable") if fail else None
    try:
        result = panel.grab()
    except OSError as exc:
        assert fail and exc is port.error, "wrong readback exception"
    else:
        assert not fail, "readback error swallowed"
        assert port.samples and result is port.samples[0][1], "did not return the raw frame"
    assert len(port.samples) == 1, "expected exactly one read"
    image = port.samples[0][0]
    src = raster(view, view.region, 0)
    for box in (image.bar, image.badge):
        if box:
            assert not intersection(src, raster(view, box)), ("overlay in capture", box)
    if clear:
        assert all(event == live for event in port.events), "clean controls blinked"
    assert port.front == port.next == live, "controls not restored after a frame"
    port.error = None
    check_clicks(panel, view, live)


def scenes():
    # Reported layouts, same-rectangle changes, and the no-space case.
    bottom = View(1280, 800, Box(158, 140, 970, 660), 150, "select", 440)
    yield bottom
    yield replace(bottom, phase="running", status_width=328)
    yield replace(bottom, phase="stalled", status_width=486)
    yield replace(bottom, region=Box(8, 0, 1264, 736))
    yield replace(bottom, region=Box(0, 0, 1280, 800), phase="running")
    yield replace(bottom, region=Box(0, 0, 1280, 800), phase="stalled")
    # Only the top band is free. Its middle bar dock wastes the badge's only room.
    yield View(930, 600, Box(0, 64, 930, 536), 120, "running", 385)
    # One logical pixel of separation can disappear under outward rounding.
    for scale in (120, 150, 160, 180, 210, 240):
        for edge in range(51, 56):
            yield View(800, 450, Box(0, edge, 800, 450 - edge), scale, "running", 290)

    rng = Random(269)
    for _ in range(96):
        w, h = rng.choice([(640, 160), (881, 533), (1536, 864), (1920, 1080)])
        left, top = rng.randrange(w // 2), rng.randrange(h // 2)
        for region in (Box(left, top, w - left, h - top),
                       Box(0, 0, w - left, h - top),
                       Box(left, 0, rng.randint(1, w - left), h)):
            scale = rng.choice([120, 144, 150, 180, 210, 240])
            for phase in ("select", "running", "stalled", "running"):
                size = rng.choice([0, 129, 301, 503, w - 24, w + 17])
                yield View(w, h, region, scale, phase, size)


def long_capture():
    """Stitch overlapping grayscale samples. A good result is byte-identical."""
    view = View(680, 180, Box(60, 72, 560, 108), 150, "running", 179)
    x, y, right, bottom = raster(view, view.region, 0)
    width, height = right - x + 1, bottom - y + 1
    overlap = 17
    step = height - overlap
    article = bytes((i * 13 + i // width * 17) % 239
                    for i in range(width * (height + 3 * step)))

    class Reader(Display):
        def read(self):
            start = len(self.samples) * step * width
            super().read()
            raw = bytearray(article[start:start + height * width])
            for box in (self.front.bar, self.front.badge):
                if box is None:
                    continue
                hit = intersection(raster(view, view.region, 0), raster(view, box))
                if hit is None:
                    continue
                a, b, c, d = hit
                for row in range(b, d + 1):
                    offset = (row - y) * width + a - x
                    raw[offset:offset + c - a + 1] = bytes([255]) * (c - a + 1)
            return bytes(raw)

    port = Reader()
    panel = Panel(port)
    result = bytearray()
    for n, size in enumerate((179, 281, 302, 473)):
        panel.show(replace(view, status_width=size))
        result.extend(panel.grab()[overlap * width if n else 0:])
    assert result == article, "progress indicator printed over the stitched article"


def replay():
    port = Display()
    panel = Panel(port)
    for i, view in enumerate(scenes(), 1):
        expected, clear = choices(view)
        port.samples.clear()
        panel.show(view)
        live = port.front
        assert not port.samples, "show caused a read"
        assert live in expected and port.next == live, ("bad live layer", view, live)
        check_clicks(panel, view, live)
        if view.phase != "select":
            for failure in (False, True, False):
                check_grab(panel, port, view, live, clear, failure)
    print(i, "views passed")


if __name__ == "__main__":
    long_capture()
    replay()
