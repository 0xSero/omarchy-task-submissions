# Saved, copied, missing from Recent

I added a screenshot hook on Omarchy. Save makes a PNG I can open from Pictures, but GTK's file picker can't find it under Recent. **Save and copy** sometimes leaves no trace. I also have files I've opened in a photo editor. Please keep their history when I save over them.

Run `python demo.py` in `/app`. Repair `capture.py` and `recent.py` there, using the standard library. The supplied objects stand in for the writer and the desktop's shared `recently-used.xbel`. Don't touch a real desktop or filesystem.

## On completion

`capture.finish(result, history)` returns the same result object. Only touch history if Recent is enabled and a file was saved. Use the writer's final absolute Linux path, even after Save As or a simultaneous clipboard copy. See `demo.py` for the fields.

Read once with `history.read()`. It returns UTF-8 XML bytes, or `None` for a missing list. Start an XBEL 1.0 list only when missing. Leave empty bytes, malformed XML and documents without an `<xbel version="1.0">` root alone. Publish one complete UTF-8 document with `history.replace(data)`. Either operation can raise `OSError`. History is best effort, so keep the capture successful and don't retry.

## How the picker matches a file

Treat the path as bytes. The picker looks up `file://` followed by the escaped path. Keep ASCII letters, digits and `-._~!$&'()*+,/:=@` literal. Escape every other byte as uppercase `%HH`. That's the URI before XML escaping. A percent sign in a filename is just a byte.

A previous hook escaped the whole path with `quote_from_bytes(path, safe="")`. The list may contain several of those old entries, one picker entry, both kinds or neither. Match only those two exact keys for this save. Old entries contain only Omasnap registrations.

## After the save

- Leave one bookmark under the picker key. Use the earliest matching `added`, or the save time for a new file. Set `visited` and `modified` to the save time. Times use the UTC format in the demo.
- Use the desktop metadata structure and namespaces in `recent.py`. Set the MIME type to `image/png`. Set one Omasnap registration with the command `omaview %u` (optionally quoted as in the hook), modified at save time. Its count is the sum of prior Omasnap counts for this path plus one.
- Keep every other application's registration and the picker entry's title, description, groups and private flag. Preserve unrelated bookmarks in order. Compare XML by meaning, including namespace URIs. Prefixes, formatting and placement of the updated item can vary.

Valid lists use the flat structure in the hook. A bookmark has the three timestamps, desktop metadata with a MIME type, and one or more applications with positive counts. Keep to this structure without inventing new fields. The list itself may have no bookmarks.
