"""Exercise one live Qt surface. Judge the rendered pixels, not a token table."""
import sys
from dataclasses import dataclass
from functools import lru_cache

from PyQt6.QtCore import QPoint, Qt, QUrl
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtQuick import QQuickView
from PyQt6.QtTest import QTest

sys.path.insert(0, "/app")
from theme import compile_skin


def rgb(value):
    return tuple(bytes.fromhex(value[1:]))


def blend(ink, alpha, base):
    return tuple(round(a * alpha + b * (1 - alpha)) for a, b in zip(rgb(ink), base))


@lru_cache(None)
def luminance(color):
    def linear(channel):
        s = channel / 255
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    x, y = sorted((luminance(a), luminance(b)))
    return (y + 0.05) / (x + 0.05)


def near(got, expected, tolerance=2):
    # A translucent Qt stroke may round twice during premultiplication.
    return max(abs(a - b) for a, b in zip(got, expected)) <= tolerance


NIGHT = dict(panel="#151a28", plain="#212739", text="#e5ecff",
             selected="#badcf8", onSelected="#152233")
DAY = dict(panel="#f2efe9", plain="#fcfaf5", text="#383549",
           selected="#342b55", onSelected="#ffffff")
MOSS = dict(panel="#333b49", plain="#283245", text="#fcffee",
            selected="#acb894", onSelected="#121c0c")
PAPER = dict(panel="#ffffff", plain="#ffffff", text="#121234",
             selected="#ede1dc", onSelected="#241208")


@dataclass(frozen=True)
class Theme:
    name: str
    colors: dict
    source: str | None
    # Effective strong focus, legacy focus, pointer, idle, specified by hand.
    ring: tuple
    focus: tuple
    hover: tuple
    idle: tuple


cold = Theme("startup", NIGHT, None, ("#e5ecff", 1, 2),
             ("#e5ecff", .25, 1), ("#e5ecff", .25, 1), ("#e5ecff", .4, 1))
day = Theme("generated", DAY, "[controls]", ("#383549", 1, 2),
            ("#383549", .25, 1), ("#383549", .25, 1), ("#383549", .4, 1))
custom = Theme("tint", NIGHT, """[controls]
focus-border = "#54ffd3"
focus-border-alpha = 0.72
focus-border-width = 4
hover-cursor-border = "#ffc95a"
hover-cursor-border-alpha = 0.76
normal-border-width = 2
""", ("#54ffd3", .72, 4), ("#54ffd3", .72, 4),
               ("#ffc95a", .76, 1), ("#e5ecff", .4, 2))
partial = Theme("ink only", DAY, """[controls]
hover-cursor-border = "#be1430"
hover-cursor-border-width = 3
focus-border = "#16168a"
""", ("#16168a", 1, 2), ("#16168a", .25, 1),
                ("#be1430", .25, 3), ("#383549", .4, 1))
wide = Theme("width only", MOSS, """[controls]
focus-border-width = 3
normal-border = "#91b3ff"
normal-border-alpha = 0.7
""", ("#fcffee", 1, 3), ("#fcffee", .25, 3),
             ("#fcffee", .25, 1), ("#91b3ff", .7, 1))
# No single gray or hue can clear both sides of this selected tile.
split = Theme("opposite surfaces", MOSS, """[controls]
focus-border-alpha = 0.12
focus-border-width = 5
""", ("#fcffee", .12, 5), ("#fcffee", .12, 5),
              ("#fcffee", .25, 1), ("#fcffee", .4, 1))
zero = Theme("hidden legacy border", NIGHT, """[controls]
focus-border-alpha = 0.0
focus-border-width = 0
""", ("#e5ecff", 0, 2), ("#e5ecff", 0, 0),
             ("#e5ecff", .25, 1), ("#e5ecff", .4, 1))


def threshold(ink):
    source = f'[controls]\nfocus-border = "{ink}"\nfocus-border-alpha = 1.0\nfocus-border-width = 1'
    return Theme(ink, PAPER, source, (ink, 1, 2), (ink, 1, 1),
                 ("#121234", .25, 1), ("#121234", .4, 1))


def pixel(image, x, y):
    return image.pixelColor(x, y).getRgb()[:3]


def inspect(image, theme, slot, chosen, stroke, strong):
    left, top, right, bottom = 22 + 150 * slot, 48, 157 + 150 * slot, 95
    panel = rgb(theme.colors["panel"])
    fill = rgb(theme.colors["selected" if chosen else "plain"])
    ink, alpha, width = stroke
    wanted = blend(ink, alpha, fill)
    keep = not strong or min(contrast(wanted, panel), contrast(wanted, fill)) >= 3

    def rays():
        for y in (top + 9, top + 23, bottom - 8):
            yield left, y, 1, 0
            yield right, y, -1, 0
        for x in (left + 11, left + 67, right - 10):
            yield x, top, 0, 1
            yield x, bottom, 0, -1

    for x, y, dx, dy in rays():
        line = [pixel(image, x + dx * d, y + dy * d) for d in range(-1, width + 1)]
        assert line[0] == panel and line[-1] == fill, ("bounds or fill", x, y, line)
        band = line[1:-1]
        if strong:
            ratios = contrast(band[0], panel), contrast(band[-1], fill)
            assert min(ratios) >= 3, ("contrast", x, y, ratios, band)
            assert all(t in (band[0], band[-1]) for t in band), ("gap", x, y, band)
            assert sum(a != b for a, b in zip(band, band[1:])) <= 1, ("stripes", band)
        if keep:
            assert all(near(c, wanted, 0 if alpha == 1 else 2) for c in band), (wanted, band)

    text = rgb(theme.colors["onSelected" if chosen else "text"])
    assert any(near(pixel(image, x, y), text, 8)
               for y in range(64, 80) for x in range(left + 22, right - 22)), "missing label"


app = QGuiApplication([])
view = QQuickView()
view.setInitialProperties({"skin": compile_skin(cold.colors.copy(), None)})
view.setSource(QUrl.fromLocalFile("/app/Shelf.qml"))
assert view.status() == QQuickView.Status.Ready, view.errors()
view.show()
view.requestActivate()
assert QTest.qWaitForWindowActive(view), "offscreen window never activated"
shelf = view.rootObject()
frames = 0


def focused_tile():
    # A valid repair may use a focus scope with a child that handles input.
    item = view.activeFocusItem()
    while item is not None:
        if item.objectName() in ("tile0", "tile1", "tile2"):
            return item.objectName()
        item = item.parentItem()
    return None


def check(theme, focus, selected, hover, enabled=True):
    global frames
    frames += 1
    QTest.qWait(24)
    frame = view.grabWindow()
    assert (frame.width(), frame.height()) == (480, 140)
    actual = shelf.property("selectedIndex")
    assert actual == selected, f"frame {frames}, selected {actual}, expected {selected}"
    expected = None if focus is None else f"tile{focus}"
    assert focused_tile() == expected, f"frame {frames}, expected focus on {expected}"
    for slot in range(3):
        strong = enabled and slot == focus
        cue = (theme.ring if strong else theme.hover if slot == hover
               else theme.focus if slot == focus else theme.idle)
        try:
            inspect(frame, theme, slot, slot == selected, cue, strong)
        except AssertionError as error:
            raise AssertionError(f"frame {frames}, {theme.name}, tile {slot}: {error}") from error


def move(slot):
    QTest.mouseMove(view, QPoint(90 + 150 * slot, 72) if slot is not None else QPoint(5, 5))


def key(code, modifier=Qt.KeyboardModifier.NoModifier):
    QTest.keyClick(view, code, modifier)


def reload(theme):
    shelf.setProperty("skin", compile_skin(theme.colors.copy(), theme.source))


move(2)
check(cold, 0, 1, 2)
key(Qt.Key.Key_Tab)
check(cold, 1, 1, 2)
reload(day)
check(day, 1, 1, 2)
key(Qt.Key.Key_Tab)
check(day, 2, 1, 2)
key(Qt.Key.Key_Return)
check(day, 2, 2, 2)
key(Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
check(day, 1, 2, 2)
shelf.forceActiveFocus()
check(day, None, 2, 2)
key(Qt.Key.Key_Tab)
check(day, 0, 2, 2)

for theme in (custom, partial, wide, split, zero, threshold("#949494"), threshold("#959595")):
    reload(theme)
    move(0)
    check(theme, 0, 2, 0)
    shelf.setProperty("strongFocus", False)
    check(theme, 0, 2, 0, False)
    move(None)
    check(theme, 0, 2, None, False)
    shelf.setProperty("strongFocus", True)
    check(theme, 0, 2, None)
    key(Qt.Key.Key_Space)
    check(theme, 0, 0, None)
    QTest.mouseClick(view, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, QPoint(390, 72))
    move(2)
    check(theme, 2, 2, 2)
    key(Qt.Key.Key_Tab)
    check(theme, 0, 2, 2)

reload(cold)
check(cold, 0, 2, 2)
shelf.setProperty("strongFocus", False)
check(cold, 0, 2, 2, False)
reload(day)
check(day, 0, 2, 2, False)
shelf.setProperty("strongFocus", True)
check(day, 0, 2, 2)
print(f"PASS: {frames} frames, {frames * 3} tile states, 12 edge samples per tile")
