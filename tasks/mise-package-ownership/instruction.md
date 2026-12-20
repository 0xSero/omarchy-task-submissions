# Retire only Omarchy's old mise tools

On upgrade, some users lose their chosen CLI versions or edited launchers. Others get packages for tools they never used. A package outage can leave a home with neither the old command nor its replacement.

Repair `/app/migrate.sh` and `/app/retire.py`. Run `bash /app/migrate.sh` from any directory with `HOME` pointing at a synthetic home. Use only the supplied offline package service, never real mise or system packages. All paths below are relative to that home. Keep the `TOOLS` mapping and `stock(command)` byte format in `retire.py` authoritative.

## What belongs to the upgrade

- `.local/state/omarchy/mise.toml` is an old receipt. Its `[managed]` keys are **full backend IDs**, not short names. Each value lists distinct version directory names in preference order, e.g. `"github:cli/cli" = ["2.8", "2.9"]`. Version names match `[A-Za-z0-9][A-Za-z0-9._+-]*`. A missing receipt means no recorded installations.
- A recorded version is live only with a regular file at `.local/share/mise/installs/<short name>/<version>/bin/<command>`. None of the components from the short name onward may be symlinks. Leave incomplete trees, unrecorded versions and unknown tools untouched. Names and versions must match exactly.
- User declarations come from `.config/mise/config.toml` and all `.config/mise/conf.d/*.toml`, including any previous `retained.toml`. A direct key of the top-level `tools` table matching either the short name or the full backend ID protects **all versions** of that tool, regardless of value or TOML notation. Ignore unrelated tables and comments. Missing files are normal; malformed TOML must cause nonzero exit before any changes or requests.

## Successful upgrade

For each unprotected tool with live recorded versions:

- If `TOOLS` names a replacement package, ensure it is installed and remove just those live recorded version directories, even if the package was already installed.
- If the package is `None`, leave the installations in place and pin the first live recorded version as a string under the short name in `.config/mise/conf.d/retained.toml`. Create it with `[tools]` only when needed. If present, this file contains just a `[tools]` section and may lack a final newline. Append without changing its existing bytes. Never modify other configs.

Independently, remove regular, non-symlink `.local/bin/<command>` files byte-identical to that command's stock launcher, including stale copies with no receipt or a protected tool. Keep everything else. Finally consume the old receipt and exit 0. A repeat run must leave the home unchanged.

## Failed upgrade and retry

Use `python -I /app/packages.py NAME [NAME ...]` for missing packages only, once per name. Under `.local/state/packages/`, `installed/NAME` means present. The service logs each attempt in `requests`; a `blocked/NAME` marker stops it with status 75. Earlier successful additions remain installed.

If the service fails, return its status and leave everything outside the package service unchanged, including launchers, pins, installations and the receipt. After the block is lifted, a fresh invocation must honor current user declarations, skip packages already installed and finish outstanding cleanup. Do not edit the service or write its state directly.
