"""Run a short adapter trace without connecting to a real display."""
from ink import Ink

laptop = dict(name="eDP-1", x=0, y=0, width=1440, height=900, transform=0, focused=True)
pad = dict(name="DP-2", x=-800, y=40, width=800, height=480, transform=0)
portrait = dict(pad, x=-480, width=480, height=800, transform=1)
trace = [
    ("layout", [laptop, pad]),
    ("id", 0), ("x", 20), ("y", 30),
    ("slot", 3), ("id", 9), ("x", 70), ("y", 25), ("syn",),
    ("x", 76), ("layout", [portrait, laptop]), ("syn",),
    ("y", 50), ("syn",),
    ("layout", [laptop]), ("x", 85), ("syn",),
    ("layout", [laptop, portrait]),
    ("id", -1), ("syn",),
    ("id", 18), ("y", 60), ("syn",),
]


def main():
    ink = Ink("DP-2", (0, 100, 0, 100))
    for event in trace:
        commands = ink.feed(event)
        if event[0] in ("syn", "layout") or commands:
            print(event[0], commands)


if __name__ == "__main__":
    main()
