# The new Files sidebar forgot my last pins

After a desktop upgrade, I edited my pinned folders in an old Files
window. The new version showed yesterday's pins. Once, it even replaced
a folder I had just pinned in the new window.

Repair only `/app/migrate.py`. Run `python folio.py` from /app for a
disposable example. Use the Python standard library and the supplied
Folio adapter. This exercise models only local pins. It never starts
the real application.

## When to migrate

`migrate(app)` returns an integer. Use the nonempty `XDG_CONFIG_HOME`
or fall back to `$HOME/.config`. The input is `gtk-3.0/bookmarks`.
The output is `folio/bookmarks.json`. Both are relative to that root.

* If anything already owns the output name (even a broken symlink),
  or the source file or Folio installation is absent, leave everything
  alone and return 0.
* An installed `gtk` version needs a later retry (75), except during
  a live upgrade (`OMARCHY_UPGRADE_TO_QUATTRO_LIVE=1`), when it should
  yield to first launch (0). A `json` installation with any `gtk`
  windows still running also yields (0). Do not create files or directories in any of these cases.
* Otherwise import once, including during a live upgrade. Never alter GTK.

## Which pins to keep

Read valid UTF-8 lines (LF or CRLF). Strip leading spaces and tabs. The first
ASCII space separates a URI from its optional label. Trim the label's
ends only. Use an empty label if absent. A tab inside a URI is invalid.

Keep only literal `file:///` URIs. Reject ASCII controls, DEL, literal
`?` or `#`, and percent signs not followed by two ASCII hex digits.
Never decode or resolve the path. For duplicate detection only, collapse
runs of slashes in the path and remove trailing slashes. Root is valid.
Keep the first original URI spelling, label and order. Ignore invalid
rows. Even an empty result imports as a JSON array. Every item has only
the string fields `uri` and `label`.

## The handoff

Stage the complete UTF-8 JSON in a unique file beside the destination.
Call `app.preview(stage)` once with its Path. GTK may change during
preview, even to content of the same size and timestamp. If the output
now exists, it wins (0). Otherwise, if the input bytes changed or the
input disappeared, discard this attempt and return 75. There are no
more source edits after preview.

Submit a stable candidate once via `app.publish(stage, output, install)`.
The adapter calls your two-Path install operation at the actual commit
boundary. A first launch can win immediately before the filesystem call,
even after a last-second existence test inside the callback.
Use a single atomic, no-replacement filesystem operation to expose the
complete candidate. No direct writes to the final name. An existing
winner is always success (0), including a symlink. A publication I/O
error with no winner means failure (1). Success returns 0.

Clean up your candidate on every outcome. Preserve unrelated files and
never use a permanent marker. A new invocation should work after a
failed one. Only the publication step can report an I/O failure other
than the input disappearing as described above.
