#!/bin/bash
set -eu
cd /app
cat >> theme.py <<'PY'


def _channels(color):
    return tuple(bytes.fromhex(color[1:]))


def _luminance(color):
    def channel(x):
        x /= 255
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    weights = (0.2126, 0.7152, 0.0722)
    return sum(weight * channel(x) for weight, x in zip(weights, _channels(color)))


def _legible(ink, surface):
    lo, hi = sorted((_luminance(ink), _luminance(surface)))
    return hi + 0.05 >= 3 * (lo + 0.05)


def _outline(palette, controls, face):
    panel = palette["panel"]
    ink = controls.get("focus-border", palette["text"])
    alpha = controls.get("focus-border-alpha", 1.0)
    width = max(2, controls.get("focus-border-width", 2))

    # Resolve opacity over the actual face exactly once. The two QML bands
    # will be opaque, even when the original token is translucent.
    channels = zip(_channels(ink), _channels(face))
    target = "#" + bytes(round(a * alpha + b * (1 - alpha)) for a, b in channels).hex()
    candidates = [target, ink, palette["text"], "#000000", "#ffffff"]
    for color in candidates:
        if _legible(color, panel) and _legible(color, face):
            return dict(outer=color, inner=color, width=width)

    def first(surface):
        return next(c for c in candidates if _legible(c, surface))

    return dict(outer=first(panel), inner=first(face), width=width)
PY
sed -i '/^    return skin$/i\    skin["rings"] = {name: _outline(palette, controls, palette[name])\n                     for name in ("plain", "selected")}' theme.py

python3 - <<'PY'
from pathlib import Path

tile = Path("ActionTile.qml")
text = tile.read_text()
begin = text.index("    Rectangle {")
end = text.index("    Text {", begin)
tile.write_text(text[:begin] + """    readonly property bool highlight: strongFocus && activeFocus
    readonly property var ring: chosen ? skin.rings.selected : skin.rings.plain

    Rectangle {
        anchors.fill: parent
        color: "transparent"
        border.width: tile.highlight ? Math.floor(tile.ring.width / 2) : tile.cue.width
        border.color: tile.highlight ? tile.ring.outer : Qt.alpha(tile.cue.ink, tile.cue.alpha)
    }

    Rectangle {
        anchors.fill: parent
        anchors.margins: Math.floor(tile.ring.width / 2)
        visible: tile.highlight
        color: "transparent"
        border.width: tile.ring.width - anchors.margins
        border.color: tile.ring.inner
    }

""" + text[end:])
PY
