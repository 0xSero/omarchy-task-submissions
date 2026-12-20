"""Run from /app. Only synthetic window geometry is used."""
from picker import hop, pick
from scene import rectangles

SCREENS = [
    {"activeWorkspace": {"id": 8}, "specialWorkspace": {"id": -37, "name": "special:notes"},
     "focused": False, "mirrorOf": "none", "scale": 1.6},
    {"activeWorkspace": {"id": 2}, "specialWorkspace": {"id": 0, "name": ""},
     "focused": True, "scale": 1.0},
    {"activeWorkspace": {"id": 12}, "mirrorOf": "eDP-1", "focused": False},
]
WINDOWS = [
    {"workspace": {"id": 8}, "at": [-1240, 42], "size": [1200, 700]},
    {"workspace": {"id": -37}, "at": [-1239, 42], "size": [1199, 700]},
    {"workspace": {"id": 2}, "at": [30, 45], "size": [960, 640]},
    {"workspace": {"id": -41}, "at": [70, 80], "size": [430, 290], "hidden": False},
    {"workspace": {"id": 12}, "at": [20, 42], "size": [1280, 720]},
    {"workspace": {"id": 2}, "at": [30, 45], "size": [500, 500], "mapped": False},
]


if __name__ == "__main__":
    editor, notes, chat = [(*w["at"], *w["size"]) for w in WINDOWS[:3]]
    hints = rectangles(SCREENS, WINDOWS)
    print("Snapshot  expected", [editor, notes, chat], "got", hints)
    # Replay the same geometry independently so a missing hint cannot mask the other failures.
    hints = [editor, notes, chat]
    print("Return    expected", notes, "got", pick(hints, (-900, 220)))
    target = hop(hints, (100, 70), 1)
    # Only the first logical column of the editor is exposed in this frame.
    lands = bool(target and target[0] == -1240 and 42 <= target[1] < 742)
    print("Tab from chat should reach the left strip at x = -1240.")
    print("Cursor", target, "on the strip" if lands else "missed the strip")
