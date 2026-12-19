After I stop recording in Omarchy, the recorder exits but Hyprland keeps a CPU core busy. It gets worse with longer recordings on my 2× panel. Even selecting the entire output in the fallback recorder can trigger it.

Repair `/app/manager.py` in this offline model of Hyprland's screencopy path. Run `python /app/replay.py` to see the symptom. The model measures allocations and ongoing framebuffer copies instead of CPU time. No real display or recorder is involved.

Keep the existing Manager interface and use the supplied renderer methods for all resource operations. Its collections are read-only to the manager.

* Each capture must submit exactly one frame and return its session ID. Reuse the same session for the same client, output, pixel rectangle and cursor policy until invalidated, even between frames or with other frames outstanding. The renderer defines the pixel conversion. Never mix different crops. A native monitor request (None) is distinct from a region covering the entire output.
* Disconnect invalidates all sessions of that client. A mode change invalidates all sessions on that output name, even if its dimensions stay the same. Stop their copy work immediately. Leave other sessions running. Repeated invalidations are harmless.
* Complete each submitted frame on its done notification. Free a stopped session exactly once, as soon as its last outstanding frame completes, or immediately if it has none. Frame completions can be out of order and can arrive after a client name or display is reused. A late completion must never retire the replacement.

Events are serial. Frame IDs are unique, each gets one done, and output changes are announced before the next capture. The model includes fractional scales above and below 1. Inputs use valid nonnegative output-local coordinates. Only manager.py is transferred for evaluation.
