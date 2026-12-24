I copied a screenshot while Omarchy was starting. Yesterday's clipboard
entries disappeared. After I cleared history and copied the same screenshot
again, its new thumbnail briefly worked and then went missing.

Run `python /app/demo.py`. Repair `/app/history.py` and `/app/prune.py`,
the two files transferred to the separate verifier. Keep the public API
and use only the Python standard library. The supplied `store.py` models
capture and storage with real files. The image bytes are synthetic.

### History in the shell

* The first `loaded(rows)` delivers the saved, newest-first, unique list
  within the limit. Accept earlier `capture(entry)` calls without changing
  visible rows, disk or cleanup jobs. Merge them in delivery order on load.
  Ignore later load callbacks. After loading, handle captures and `clear()`
  immediately. Clear is only called after load.
* The last delivery wins position. Compare text exactly, including final
  newlines, and images by full path. For a repeated image path retain the
  entire record with the highest numeric `gen` in the batch or current list
  (absent means zero, last delivery wins ties). Distinct text and image rows
  can have the same string. Do not mutate inputs.
* Limit the final list after deduplication. The limit can be zero.
  Call `store.save` once per changed result, including at most once for the
  entire startup batch. A plain load or unchanged result needs no write.
  **After** saving, pass retired image records to `store.defer` in one
  nonempty batch per transition. Include images captured and evicted before
  load finishes, even if the final list is unchanged. Use one record per
  absent path with the same generation rule. Keep retained paths out.
  Only the worker removes files.

### Detached worker

`python /app/prune.py STATE_DIR` reads one JSON batch from stdin. It may
run much later or twice. A capture of identical pixels replaces the file
at the same path. Its event may still be in transit. A row may also be
live again, and a filesystem can reuse a previously freed inode.

* Coordinate with capture and save via the same blocking exclusive
  `flock` on `clipboard-images/.lock` (see `store.locked`). Check current
  history and file identity under that lock and hold it through removal.
* Delete only unreferenced regular files directly in this image directory
  named with 64 lowercase hex digits and `.png`. Both the inode and the
  file's own capture number (`store.image_generation(path)`) must match
  the retired record's `inode` and `gen`. Skip links, missing paths,
  unrelated files and legacy records missing either value. Never sweep
  the directory.
* If the history file is unavailable, invalid JSON or not a list, leave
  everything alone. If the cache directory has disappeared, leave it gone.
  These skips and already completed jobs are successful. History itself
  belongs to the shell.
