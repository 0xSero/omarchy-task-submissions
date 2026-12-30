# Keep the selected file when three names look alike

An old disk has three folders that Files displays as `Job�`. One contains
photos. Opening its row shows another folder's contents. After a refresh,
F2 can even rename a new arrival at the old path.

Repair `/app/fileops.py` and `/app/panel.py` in this offline Files model.
Run `python /app/demo.py` to see the problem. Keep the function signatures
and the row schema. The UI sends rows through JSON between processes.

## Opening a folder

- `uri(path)` turns absolute POSIX path **bytes** into a local ASCII file URI.
  Use `file://` followed by the path. Leave only ASCII letters, digits,
  `-._~` and slash unescaped. Escape other bytes as uppercase `%HH`.
  `native(url)` reverses this exactly once. Only canonical local URIs occur.
- `read_folder(url)` lists every direct entry once, including hidden entries.
  Each row has exactly four fields. `uri` is the full file URI, `label` is
  the basename decoded as UTF-8 with replacement, `key` is the decimal
  device and inode joined by a colon, and `folder` is a boolean.
  Sort by case-folded label, then raw basename bytes. Keep duplicate labels.
  Never normalize names or use the display text as a path.

## Refreshing selection

`remap(before, after, selected)` receives two row snapshots of one directory
and a list of selected old URIs. Snapshots can arrive in any row order.
The directory may have changed again. Use only these snapshots.

1. Pair every row that still has **both** the same URI and the same key.
   Include rows outside the selection when deciding these pairs.
2. Among remaining rows, follow a rename only if the key has exactly one
   old row and exactly one new row. Drop ambiguous or vanished entries.
   A different key at the old URI is a replacement.
3. Return the new URIs in selection order. Ignore unknown and repeated
   selections. Do not modify the input lists or their rows.

## Renaming with F2

`rename(row, new_name)` renames the exact entry within its current parent
and returns the new URI. The new name is a valid single UTF-8 component.
Return `None` without changing anything if the source is gone (even if its
parent is now a file), its key has changed or the destination already
exists, including the same path or a second hard link.
Other names, hard links and file contents must survive.

Use only the Python standard library and the supplied directory trees.
Fixtures contain regular files, directories and hard links on Linux.
No symlinks, inode reuse, permission failures or changes during a call
are in scope. All changes between calls are deliberate.
