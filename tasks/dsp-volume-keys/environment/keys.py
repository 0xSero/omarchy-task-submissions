"""Thin keyboard binding that returns the OSD line."""
import sys

from sink import pactl, resolve, rows


def main(action):
    try:
        name = resolve()["name"]
    except ValueError:
        name = pactl("get-default-sink")

    if action == "mute-toggle":
        pactl("set-sink-mute", name, "toggle")
    else:
        pactl("set-sink-volume", name, "+5%" if action == "raise" else "-5%")
        pactl("set-sink-mute", name, "0")

    selected = next(s for s in rows("sinks") if s["name"] == name)
    left = selected["volume"]["front-left"]["value_percent"]
    print(name, left.rstrip("%"), "muted" if selected["mute"] else "live")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"raise", "lower", "mute-toggle"}:
        sys.exit(2)
    main(sys.argv[1])
