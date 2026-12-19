GNOME Keyring drops cleartext `.keyring` files on boot when clients (such as
Proton VPN SSO or OAuth helpers) store unescaped multiline `secret=` values.
`/app/omarchy/bin/omarchy-keyring-repair` is supposed to repair damaged
cleartext keyrings in place without data loss, but the current implementation
corrupts secrets, damages binary keyrings, splits Unicode line separators, and
silently rewrites ambiguous files.

Fix `/app/omarchy/bin/omarchy-keyring-repair`. Only that file is collected for
checking.

Environment notes:

- `omarchy-keyring-repair` scans `*.keyring` files in `$OMARCHY_KEYRING_DIR`
  (falling back to `${XDG_DATA_HOME:-$HOME/.local/share}/keyrings`). If the
  directory does not exist, exit `0`.
- `/home/demo/.local/share/keyrings/Default_keyring.keyring` contains a sample
  damaged cleartext keyring for manual testing.

What must change:

- **Skip untouched files byte-for-byte (do not rewrite):**
  - Binary keyrings starting with `GnomeKeyring\n\r\0` or `GNUPG`.
  - Clean cleartext keyrings with no bare continuation lines (re-running on a
    repaired keyring must also be a no-op without rewriting it).
  - Non-`.keyring` files in the directory.
- **Exact GLib `GKeyFile` escaping and line-ending handling:**
  - Fold unescaped multiline `secret=` continuations inside `[N]` item sections
    into a single `secret=<escaped>` line using GLib `GKeyFile` string escaping:
    leading spaces encoded as `\s`, `\` as `\\`, `\n` as `\n`, `\r` as `\r`,
    and `\t` as `\t` (non-leading spaces stay literal spaces).
  - Split strictly on `\n` (not Python `str.splitlines()`), preserving `CRLF`
    vs `LF` file line endings (without leaking `\r` into the folded secret) and
    preserving `U+2028` Unicode line separators verbatim.
  - Preserve valid `[keyring]` properties (including `lock-timeout`), item
    metadata (`item-type`, `display-name`, `ctime`, `mtime`), and valid legacy
    `[N:attributeM]` and `[N:aclM]` subsections.
- **Fail closed on ambiguity (exit `1`, leave ambiguous file byte-for-byte
  untouched, while still repairing other valid damaged `.keyring` files in the
  same directory):**
  - Unknown `[...]` bracket lines anywhere in the file (e.g. a forged header
    inside a secret).
  - Duplicate section headers, missing `[keyring]` first section, or
    out-of-order / mismatched `[N:attributeM]` / `[N:aclM]` subsection indices
    or parent item IDs.
  - Bare continuation lines inside `[keyring]`, `[N:attributeM]`, or
    `[N:aclM]` sections (only `[N]` item `secret=` values may be folded).
  - Trailing `#` comment lines after a multiline secret when no trailing
    `ctime=`/`mtime=` metadata fences them off from the secret.
  - Duplicate or unfenced `ctime=`/`mtime=` lines inside a multiline secret
    body.
- **Safe atomic writes:**
  - Commit repaired keyrings atomically via a temporary file in the same
    directory with `0600` permissions (never group- or world-readable) and
    `fsync` + `os.replace`.
