# omarchy update stays broken after an interrupted upgrade

`omarchy update` keeps failing on every run after an upgrade was interrupted with power loss. Pacman reports unowned files from packages that are not part of Omarchy's own allowlist, and `omarchy-update-system-pkgs-when-conflicted` exits without printing anything. The user is stuck in a loop:

```text
error: failed to commit transaction (conflicting files)
owe: /usr/bin/owe exists in filesystem
owe: /usr/bin/owed exists in filesystem
owe-lockfeed: /usr/lib/qt6/qml/Owe/LockFeed/qmldir exists in filesystem
Errors occurred, no packages were upgraded.
```

An interrupted `openssl` upgrade causes the same loop for `openssl-3` (`/usr/lib/libcrypto.so.3` exists in filesystem), and the current handler only recognizes `omarchy`, `omarchy-dev`, `omarchy-settings`, `omarchy-settings-dev`, and `linux-omarchy-dtbs`.

Fix `/app/bin/omarchy-update-system-pkgs-when-conflicted`. The existing crash recovery behavior must keep working, and it must safely clear unowned file conflicts for any valid Arch package name.

## Required behavior

- Keep the existing entry guard: the script only acts on a pacman error report when `OMARCHY_UPDATE_CONFLICT=1`, and reads the report path from its first argument. Preserve the existing `unresolvable package conflicts detected` path and existing quarantine layout (`OMARCHY_REPLACED_DIR`, default `/var/lib/omarchy/replaced`, mirroring each full path outside its original directory). Keep an existing quarantined copy as a numbered backup rather than overwriting it.
- Parse file-conflict lines with a valid Arch package name (`[a-z0-9@._+-]+`) and the pacman format `<package>: <path> exists in filesystem`. Accept any such package name for **unowned** conflicts, including `owe`, `owe-lockfeed`, `openssl-3`, `pkg@1+foo`, and `pkg.name`.
- Never treat a line ending in `(owned by ...)` as unowned. Pacman-owned conflicts belong to another package.
- Enforce all-or-none parity. If any conflict line is owned, or is an unparseable/malformed conflict line, refuse with a non-zero exit status, print a clear diagnostic to stderr explaining why, and touch no filesystem paths. Do not move a subset.
- Re-check live ownership of every candidate path with `pacman -Qo` before moving anything. If any candidate is owned, refuse with a non-zero exit, print a diagnostic, and move nothing.
- Respect the existing `omarchy-lifecycle-dispatch --resolve update-takeover` guard. When a platform hook exists, pass every takeover path to `update-takeover`; if the hook refuses, move nothing, do not retry, print which files are kept, and exit non-zero.
- Handle paths literally and safely: spaces, glob metacharacters (`*`, `?`, `[`), existing directories, and symlinks (symlinks must be moved as links, never dereferenced or followed into their targets). Use literal quoting and `--` where needed so names cannot become options or patterns.
- Quarantine all conflicting paths, then retry the upgrade via `OMARCHY_UPDATE_RETRY=1 omarchy-update-system-pkgs`. If the retry succeeds, exit 0 with the conflicting paths cleared. If the retry fails, restore every quarantined file, symlink, and directory intact and exit non-zero.
- If the report is some other pacman failure with no file-conflict lines, refuse cleanly with a non-zero exit and a short diagnostic on stderr, without moving files or retrying.

The environment is offline and provides `bash`, GNU `grep`, and `coreutils`. The script will be exercised with mocked `pacman`, `sudo`, `omarchy-lifecycle-dispatch`, and `omarchy-update-system-pkgs` against synthetic paths.
