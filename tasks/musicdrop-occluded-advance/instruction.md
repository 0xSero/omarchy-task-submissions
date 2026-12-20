# MusicDrop stops advancing when its window is not visible

MusicDrop keeps playing audio when its window is hidden behind another
workspace or minimized, but playback gets stuck at the end of a track and
progress stops being saved. Fix `/app/app.py`; do not change the runtime or
the queue.

Run `python /app/replay.py` to reproduce the failure. Use only the Python
standard library.

## Runtime contract

`framework.Runtime.step(app, visible, now)` drives the app:

- On every step it calls `app.logic(ctx)` when the app defines `logic`.
- When `visible` is true it then calls `app.ui(ctx)` to paint.
- When `visible` is false it does not call `ui`; the compositor has hidden
  the window, so eframe runs only the logic callback.

`FakeMpv.poll()` returns one queued event or `None`; an event is a tuple
`("end-file", path)`. `app.logic`/`app.ui` must leave `player.events`
empty after a step, even when several events are queued, so playback never
falls behind.

## Required behavior

- When a playing track reaches `end-file`, advance according to
  `Queue.advance_auto()`: play/replay the returned path, or stop on
  `("stop", None)`. Use `start_track(path, 0.0)` for the next track and
  ignore stale `end-file` events for a track that is no longer loaded.
- This must work while the window is hidden as well as while it is visible.
- A visible frame runs background work once, not once in `logic` and again
  in `ui`.
- When paused/stopped, `end-file` must not start another track.
- Background work also saves progress with `store.save(snapshot)` whenever
  at least 5 seconds have passed since the last save. It must continue while
  hidden. Pass a snapshot dict containing at least `current` and `position`
  (use `0.0` when nothing is loaded).
- Keep UI-only painting in `ui`; it must still set `ctx.painted = True` when
  visible. Do not remove the `Queue` behavior.

The verifier imports `MusicDropApp`, `Queue`, and `FakeMpv` from `/app` and
checks both hidden and visible runs.
