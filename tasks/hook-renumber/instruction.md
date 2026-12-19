# Upgrade a hook pack without running a hook twice

Our Omarchy plugin pack changed `post-update.d` priorities. After upgrading,
two scripts that traded filenames lost one hook completely, a disabled hook
came back, and a local edit vanished. `/app/bin/omarchy-hook` runs every
regular non-`.sample` file in `~/.config/omarchy/hooks/post-update.d` in name
order, so stale copies and resurrected hooks break updates.

Run `/app/fixtures/sample/reproduce.sh` to see the broken upgrade and hook
execution. Repair `/app/bin/omarchy-hook-upgrade`, `/app/lib/planner.py`, and
`/app/lib/apply.py` using only Bash and Python's standard library. Never
execute hooks during an upgrade.

## CLI contract

    /app/bin/omarchy-hook-upgrade <hooks-dir> <receipt.json> <incoming.json>

* `<hooks-dir>` is an existing directory. `<receipt.json>` is an existing JSON
  file outside `<hooks-dir>` containing the last shipped manifest.
  `<incoming.json>` is a read-only JSON file containing the new manifest.
* Each manifest maps a stable plugin ID to `[filename, text]`. Filenames are
  unique within each manifest and are plain visible basenames (spaces allowed).
  All shipped text is UTF-8; treat live hook contents as arbitrary bytes.
* Do not modify `<incoming.json>`. No concurrent writers or I/O faults.

## Upgrade rules

Plan and validate the whole upgrade against the original tree before writing:

* For an existing ID present as a regular file, compare live bytes with the
  old and new shipped UTF-8 bytes. Take new bytes if live equals old. Keep
  live bytes if upstream text did not change or live already equals new.
  Otherwise conflict. Carry live permission bits with that ID across renames.
* A missing old file is an opt-out. Keep that ID absent even across a rename
  or upstream content change. Retiring an ID removes its unmodified file or
  accepts its absence, but conflicts on a local content change.
* New IDs install with mode `0755`. Any destination (including a reserved
  opt-out name) may reuse an old manifest slot, including in a multi-hook
  cycle. Any occupied destination outside old manifest slots conflicts, even
  if its bytes match. Any symlink (even dangling), directory, FIFO, or other
  non-regular entry in an old slot conflicts. Never follow symlinks. Regular
  files have no hard links.
* On any conflict exit non-zero without writing anything to `<hooks-dir>` or
  `<receipt.json>`. On success exit `0` and replace `<receipt.json>` with the
  incoming manifest (including opt-outs). Leave all unrelated files untouched
  and leave no staging or temp files behind. Replaying the same upgrade must
  succeed and preserve contents and modes.
