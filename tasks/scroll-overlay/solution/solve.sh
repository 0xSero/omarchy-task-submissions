#!/bin/bash
set -eu
cat > /app/layout.py <<'PY'
from desktop import Layer


def pixels(box, scale, border=0):
    left = box.x * scale // 120
    top = box.y * scale // 120
    right = ((box.x + box.w) * scale + 119) // 120
    bottom = ((box.y + box.h) * scale + 119) // 120
    return left - border, top - border, right + border, bottom + border


def separate(a, b):
    return a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def clear(view, box):
    return separate(pixels(view.region, view.scale120), pixels(box, view.scale120, 1))


def layout(view):
    bars = view.bars()
    candidates = [b for b in bars if clear(view, b)] or bars
    badges = [s for s in view.badges() if clear(view, s)]
    for bar in candidates:
        for badge in badges:
            if separate(pixels(bar, view.scale120, 1), pixels(badge, view.scale120, 1)):
                return Layer(bar, badge)
    return Layer(candidates[0])
PY
cat > /app/panel.py <<'PY'
from desktop import Layer
from layout import clear, layout


class Panel:
    def __init__(self, surface):
        self.surface = surface

    def _display(self, layer):
        self.surface.queue(layer)
        self.surface.present()

    def show(self, view):
        self.view = view
        self.layer = layout(view)
        self._display(self.layer)

    def hit(self, x, y):
        for name, button in self.view.buttons(self.layer.bar):
            if button.contains(x, y):
                return name
        return None

    def grab(self):
        if clear(self.view, self.layer.bar):
            return self.surface.read()
        self._display(Layer(badge=self.layer.badge))
        try:
            return self.surface.read()
        finally:
            self._display(self.layer)
PY
