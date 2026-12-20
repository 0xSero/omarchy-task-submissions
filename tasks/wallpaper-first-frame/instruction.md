# Stop wallpaper flashes at the video handoff

Starting a video can blank a desktop, and switching back can briefly show an old wallpaper. Repair `/app/shell.py` and `/app/player.py`. Keep the supplied compositor and trace runner `/app/replay.py` unchanged. Use Python's standard library only.

Run `python /app/replay.py` with one JSON array per input line. Each reply reports every connected output's visible layer and pixels, plus every visible change during that event, including intermediate flashes. Images are 2×2 grayscale buffers (four bytes in hex). Black pixels are valid content; a blank output is not.

- `["plug", port, connection, image]` starts with an opaque still. `["unplug", port]` drops that output immediately. Ports operate independently.
- `["still", port, image]` cancels playback. From a visible still, preserve the existing one-step dissolve (floor of each pair's average, then the new still), even during startup. From visible video, show the new still directly, with no intermediate image.
- `["play", port, job]` replaces any previous job. Keep the exact visible layer and pixels until a new frame can take over, even when replacing another video. Never resume a superseded job.
- Callbacks begin with `[event, port, connection, job]`. Ignore callbacks for disconnected outputs, old connections and inactive jobs. Connection numbers are unique per port; job numbers are unique only within a connection. All numbers, including frame serials, can be zero.
- `started` is not a frame. `decoded` adds `serial, image` to the callback. The decoder lends its buffer only for that callback. `presented` adds just `serial` and confirms that exact frame for the video layer. Only a previously decoded, newer frame may take over. Serials order playback within a job, not callback arrival. Decodes are unique; ignore premature, repeated and regressive confirmations. Do not wait for gaps.
- `["gate", port, false]` prevents the compositor from releasing the still. Keep showing it. On `true`, immediately reveal the latest confirmed frame of the current job, if any. This gate affects only releasing a still, not painting one or updating visible video.
- `timeout` cancels startup only until the first valid confirmation, even if release is blocked. `error` ends the job at any point. On cancellation or failure freeze what is actually visible; no delayed release or fallback to an earlier wallpaper.

Use the existing display operations. Process each event synchronously, without timers or real media.
