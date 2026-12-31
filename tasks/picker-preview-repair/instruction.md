The Omarchy theme picker still has labels, but several previews are blank after an interrupted preload. Reopening it doesn't help. Even removing one bad JPEG can leave the same tile blank. Run `bash /app/example.sh` for a reproduction.

Repair `/app/picker.py` and `/app/thumbnail.sh` in this reduced PNG-only selector. Keep its two entry points and the menu’s lazy option.

* `python /app/picker.py --print-rows DIR` must print absolute source/thumbnail pairs, tab-separated, one per line in catalog order. Reuse healthy JPEGs and repair missing or broken ones in place. If a conversion fails, skip only that row, exit successfully and retry it on the next eager open.
* Adding `--lazy-thumbnails` is the interactive read. For each unavailable thumbnail, show the source PNG in the second column. Never render or wait for a renderer in this mode. The next read should pick up any completed repair.
* `bash /app/thumbnail.sh SOURCE TARGET` is also invoked by the preloader. It should return zero only for a usable target. Both eager callers must cooperate with the preloader's exclusive flock on `TARGET.lock`. Overlapping requests for a successful repair should do one conversion. An independent theme must still be usable while another is rendering.

Use the installed `render-preview SOURCE OUTPUT.jpg` command via PATH. Treat any nonzero exit as failure. Even a successful process can leave damaged output. JPEGs must fully decode without warnings (e.g. `djpeg -outfile /dev/null FILE` exits 0). Never expose an unfinished write under the public target. Leave the old target, or its absence, intact if rendering fails. Clean up your temporary files. Only catalogs, previews and their locks should persist in the cache.

Both menu modes share the existing `catalog.py` format in XDG_CACHE_HOME. Keep the full canonical mapping on disk, including temporarily unavailable entries. Older catalogs may have omitted failed rows. Restore those gaps and leave complete catalogs untouched. Keep healthy thumbnails unchanged, including when a source is added, updated or removed. Don't alter sources, other generations or unrelated files.

Inputs are ordinary paths without tabs or line breaks. Existing catalog files have canonical rows in order, possibly with gaps. The directory is stable during each call. Size or nanosecond mtime changes identify new versions. No desktop or network is needed.
