#!/bin/bash
set -eu

# The fix proposed upstream: ask for the same namespaces without id mappings
# first. That form fails cleanly where user namespaces are refused, so the
# mapping form, which starts its helper before it knows, only runs where they
# work.
python3 -I - /app/test/shell.d <<'PY'
import sys
from pathlib import Path

root = Path(sys.argv[1])
edits = {
    "base-test.sh": [(
        "\n# WAYLAND_DISPLAY proves the variable was inherited",
        "\n# util-linux unshare forks a helper to write --map-users, --map-groups and\n"
        "# --map-auto mappings before it calls unshare(2). When that call fails, as in a\n"
        "# sandbox that refuses user namespaces, unshare exits and leaves the helper\n"
        "# blocked for good with the caller's stdout open: the test skips and exits, but\n"
        "# a reader waiting for EOF on a pipe to that stdout waits forever. The same\n"
        "# namespaces without mappings fail cleanly, so ask this before trying a mapping\n"
        "# form.\n"
        "user_namespace_available() {\n"
        "  unshare --user --mount true >/dev/null 2>&1\n"
        "}\n"
        "\n# WAYLAND_DISPLAY proves the variable was inherited",
    )],
    "windows-vm-mount-boundary-test.sh": [(
        "  if unshare --user --map-auto --map-root-user --mount true 2>/dev/null; then\n",
        "  if user_namespace_available && unshare --user --map-auto --map-root-user --mount true 2>/dev/null; then\n",
    )],
}
for name, pairs in edits.items():
    path = root / name
    text = path.read_text(encoding="utf-8")
    for old, new in pairs:
        if text.count(old) != 1:
            sys.exit(f"{name}: expected one match for {old!r}")
        text = text.replace(old, new)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
PY
