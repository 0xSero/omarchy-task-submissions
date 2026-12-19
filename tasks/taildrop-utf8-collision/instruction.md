Taildrop deliveries with long filenames near the filesystem's 255-byte name limit can get stuck. When the destination already has the same name, the receiver appends `-N` to the basename; for a long multibyte UTF-8 filename the candidate exceeds `NAME_MAX` bytes, so claiming the name fails, the file stays in staging, and no notification is shown.

Repair `/app/bin/omarchy-tailscale-receive` so incoming files are delivered reliably while preserving the existing Taildrop workflow.

Required behavior:

- The landing filename must fit within `NAME_MAX` bytes for the destination (use `getconf NAME_MAX "$destination"`; the pathname argument is required on Linux, and fall back to 255 if unavailable/undefined). When no collision exists, keep the exact original filename.
- On collision, preserve the extension and a numeric collision suffix, but shorten the stem to make room for `-N` + extension. Never cut in the middle of a multibyte UTF-8 character; the resulting basename must be valid UTF-8 and at most `NAME_MAX` bytes.
- Claiming must remain atomic and must never overwrite an existing file or symlink. A broken symlink at a candidate name counts as taken; try the next name.
- If claiming fails because the link itself fails (not because the name is taken), keep the staged file for the next run and print a useful error message to stderr. Do not silently lose the file or spin forever.
- Successful delivery removes the staged file, prints the claimed path, and announces/sends notifications using the actual claimed path. Preserve image notification (`--image`) for image extensions, `--exec xdg-open`, `--once` mode, staging directory behavior, and normal delivery when no collision exists.
