An offline T2 upgrade sometimes schedules a conflicting audio package, leaves the retired repository active, or changes which repository owns a mirror. A failed reload can also leave the next upgrade with a half-edited configuration. Repair `python /app/migrate.py ROOT` in `/app/migrate.py` only. Use Python's standard library and the supplied scratch tree, never the host package manager.

### Inputs and intended change

- `ROOT/installed.json` maps exact installed package names to arrays of capabilities they provide. The reinstall plan is a sorted JSON array of `omarchy/NAME` strings for installed packages named `apple-t2-audio-config` or `t2fanrd` only. Do not change the inventory.
- Start at `ROOT/etc/pacman.conf`. In these UTF-8 files, trim whitespace for parsing. Blank lines and whole lines beginning with `#` after trimming are ignored. `#` elsewhere is literal. `Include = /etc/...` (optional spaces around `=`) splices files inline, recursively, in sorted Python `glob` order relative to ROOT. Paths may contain spaces. All inputs are valid, acyclic and confined to ROOT; symlinks point to regular files.
- In each originally reachable physical file, remove every `[arch-mact2]` header and all lines through **but not including** the next section header in that same file, or to its end. This includes any comments and Includes in the removed range. Keep the file even if empty. Preserve every other byte, file modes, symlinks and unrelated files.
- This local edit is safe only if the resulting effective configuration equals the old effective configuration minus the retired sections. Compare the ordered stream of trimmed non-comment, nonblank lines after Include expansion, including headers, directives and repetitions. Sections last until the next header in this stream, even across file boundaries. If the streams do not match after the intended removal, fail without reloading; do not try a different rewrite.

### Transaction

`ROOT/state` exists. If `ROOT/state/t2` already exists, return success without doing anything. Otherwise, even if no edits are needed:

1. Apply only a safe migration. Run the supplied `python reload.py` once with ROOT as its working directory and no arguments to the script. It must see the final configuration, no temporary files under `etc`, and no `state/t2`. It records its calls in `reload.log` and returns zero to accept or nonzero to reject.
2. Only after acceptance publish `state/t2/reinstall.json` and the original bytes and modes of exactly the changed files under `state/t2/originals/` using their resolved ROOT-relative paths (e.g. `originals/etc/pacman.conf`). Return zero.
3. On failure return nonzero, restore the original tree except for the reload log, and leave no `state/t2`. Leave no scratch files on either outcome. Assume ordinary writable files, one process and no crashes.
