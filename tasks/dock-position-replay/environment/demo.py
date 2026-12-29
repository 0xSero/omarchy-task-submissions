"""Reproduce a dock swapping the connector names of two identical panels."""

from layout import plan

monitors = [
    dict(name="DP-3", x=0, y=0, width=1920, height=1080, scale=1.5, transform=0),
    dict(name="DP-4", x=1280, y=0, width=1920, height=1080, scale=1.5, transform=0),
]
identities = {"DP-3": "Studio 24 B", "DP-4": "Studio 24 A"}
settings = (
    "1920x1080@60\t0x0\t1.5\t0\tStudio 24 A\n"
    "1920x1080@60\t1280x0\t1.5\t0\tStudio 24 B\n"
)

live = {m["name"]: (m["x"], m["y"]) for m in monitors}
for name, x, y in plan(monitors, identities, settings):
    print(name, "→", x, y)
    for other, (ox, oy) in live.items():
        if other != name and abs(x - ox) < 1280 and abs(y - oy) < 720:
            raise SystemExit(f"{name} would overlap {other}")
    live[name] = (x, y)
if live != {"DP-3": (1280, 0), "DP-4": (0, 0)}:
    raise SystemExit("Studio 24 A is still on the wrong side")
print("Studio 24 A is back on the left")
