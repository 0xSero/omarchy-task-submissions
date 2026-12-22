"""Replay the panel without a Wayland session or any actual screen data."""
from desktop import Box, Surface, View
from panel import Panel

surface = Surface()
panel = Panel(surface)
for phase, size in [("select", 440), ("running", 328), ("stalled", 486)]:
    view = View(1280, 800, Box(158, 140, 970, 660), 150, phase, size)
    panel.show(view)
    print(phase, "live:", surface.shown)
    print("presses:", [(name, panel.hit(b.x + 4, b.y + 4))
                       for name, b in view.buttons(surface.shown.bar)])
    if phase != "select":
        print("sampled:", panel.grab())
