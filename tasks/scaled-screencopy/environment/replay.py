"""Synthetic trace of the Omarchy recorder fallback, without a Wayland server."""
from manager import Manager
from renderer import Output, Renderer, Request

panel = Output("eDP-1", 2, (1512, 982))
# wf-recorder 0.6.0 also sends capture_output_region for -o.
for option, region in [("-g", (7, 3, 840, 530)), ("-o", (0, 0, *panel.size)),
                       ("native monitor capture", None)]:
    gpu = Renderer()
    manager = Manager(gpu)
    for frame in range(120):
        manager.capture(Request("recorder", panel, region, True), frame)
        manager.done(frame)
    manager.disconnect("recorder")
    print(option, "allocations:", gpu.allocations, "copies after stop:", len(gpu.copying),
          "buffers retained:", len(gpu.live))
