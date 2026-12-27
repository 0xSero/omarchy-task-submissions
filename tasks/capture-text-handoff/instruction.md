# One keypress, one copy

Holding the Omarchy Capture Text shortcut stacks pale selection overlays.
After a slow scan I can get “Text copied” and paste the *previous* text.
I want the screen back as soon as the pixels are captured, even if OCR
takes a while.

Fix only `/app/capture.py`. It runs as a **new process** for each keypress
with one argument, an existing directory that identifies the desktop
session. Use Python's standard library and the provided `desktop.call`
bridge. The bridge is a stand-in for desktop tools. Its line protocol
on stdin/stdout is reserved. No real display, clipboard or OCR is used.

## Shortcut behavior

From before the first desktop request until the last reply, allow only
one capture per session directory. A repeat must immediately exit 0
without making any desktop calls or waiting for the first capture.
Different directories must work concurrently, even with identical
basenames. If a process dies, a new capture must work in that directory
without manual cleanup. The desktop drops its overlay on disconnect.
You can leave a reusable coordination file in the session directory.
Leave other files alone.

## Desktop calls in order

1. `call("freeze")` returns an opaque ticket. Pass it to
   `call("pick", ticket)`. A rectangle is an opaque string. A `None`
   result means cancel.
2. With a rectangle, `call("grab", ticket, rectangle)` returns an image
   ID. Keep the overlay until this call finishes. Release every acquired
   ticket exactly once with `call("thaw", ticket)`, including on cancel
   and pick or grab errors. Wait for thaw before starting OCR.
3. `call("recognize", image_id, languages)` returns a string. Forward
   `OMARCHY_OCR_LANGS` unchanged, defaulting to `eng` when absent. Drop
   trailing LF characters only. Preserve indentation, spaces, Unicode
   and internal line breaks. Treat empty or whitespace-only output as
   a failed capture.
4. `call("copy", text)` returns a boolean. Only a true result means
   the new text is on the clipboard. Then request `call("notify")`
   once. Hold the session until the notification returns.

A service can raise `RuntimeError`. Stop on failure, apart from required
cleanup. Never retry a desktop request. Return status 0 for a completed
copy (including a failed notification), cancellation or a busy session.
Return 1 for any other failure, including a failed thaw. Never announce
an unconfirmed copy.

For a quick manual run, create an empty directory and start
`python capture.py 'path to directory'`. At each printed request enter
one JSON line such as `{"value":"overlay-1"}` for freeze,
`{"value":null}` for cancel and again for thaw, or
`{"error":"unavailable"}` to simulate a service failure.
