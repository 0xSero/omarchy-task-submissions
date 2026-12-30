# Repair batch restore in the Files window

The Files application keeps one trash-info record for every item that was
deleted. restore_selected receives selected (volume, trash-slot) keys and
should restore every item to the path recorded in its note.

Several real-world cases are broken in /app/catalog.py and /app/restore.py.

- Two mounted volumes can use the same trash-slot name. Their records must not
  overwrite one another in the catalog.
- A selected folder can have a selected child. If the original folder already
  exists, the file operation chooses a free name such as Project (2). The
  child must follow the folder to Project (2)/child.txt, even when the child
  appeared first in the selection.
- One item can fail because its volume is busy. That item should stay in Trash
  while independent selected items continue restoring.
- Path values use percent encoding. A plus sign in a filename must remain a
  plus sign.

Keep the Desk API unchanged. Desk.restore_one performs the filesystem
operation and returns the path it actually used. Update the catalog and the
controller so the returned path is used when restoring descendants. The
operation must remain offline and must not read or write outside the supplied
volumes.

Run the local demonstration with python /app/demo.py. The verifier exercises
nested collisions, same slot names on two volumes, percent-encoded names, and
per-item failure isolation.
