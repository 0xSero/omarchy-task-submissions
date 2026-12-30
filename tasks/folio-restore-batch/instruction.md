# Repair batch restore in the Files window

The Files application keeps one trash-info record for every deleted item.
`restore_selected(desk, selection)` receives distinct (volume, trash-slot)
keys. Return a dictionary mapping each selected key to its actual destination
or `None` if missing or unsuccessful. Leave unselected items alone.

Several real-world cases are broken in /app/catalog.py and /app/restore.py.

- Two mounted volumes can use the same trash-slot name. Their records must not
  overwrite one another in the catalog.
- A selected folder can have a selected child. If the original folder already
  exists, the file operation chooses a free name such as Project (2). The
  child must follow the folder to Project (2)/child.txt, even when the child
  appeared first in the selection.
- A folder can itself contain an occupied name. Follow the nearest restored
  ancestor on the same volume, including through multiple renames. A live
  folder with a similar name must remain untouched.
- One item can fail because its volume is busy. Leave that item and any
  selected descendants of a failed folder in Trash for a retry. Continue
  restoring independent items, even on the same volume.
- Decode percent-encoded UTF-8 paths exactly once. Keep literal plus signs.
  Absolute paths are already on their volume. Resolve relative paths from
  the volume root.

Keep the Desk API unchanged. Desk.restore_one performs the filesystem
operation and returns the path it actually used. Update the catalog and the
controller so the returned path is used when restoring descendants. The
operation must remain offline and must not read or write outside the supplied
volumes. Fixtures use ordinary files and folders with valid paths and
at most one selected folder per original path on each volume.

Run the local demonstration with python /app/demo.py. The verifier exercises
nested collisions, same slot names on two volumes, percent-encoded names, and
per-item failure isolation.
