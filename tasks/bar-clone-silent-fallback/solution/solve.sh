#!/bin/bash
# Reference fix, as applied in the real incident:
#  1. vendor ScreenMoveRemap.qml (deleted upstream in 4.6) into the clone,
#     taken from the previous Omarchy package left in the pacman cache;
#  2. only bind the PluginBarApi properties that the 4.6 API still has, so
#     bindPluginBarApi no longer throws before syncPluginBarApiObjects.
set -euo pipefail
clone="$HOME/.config/omarchy/plugins/demo.bar"

python3 - "$clone" <<'PY'
import re, sys, tarfile
from pathlib import Path

clone = Path(sys.argv[1])
pkg = sorted(Path("/var/cache/pacman/pkg").glob("omarchy-4.0.6-*.pkg.tar.*"))[-1]
with tarfile.open(pkg) as tar:
    member = tar.getmember("usr/share/omarchy/shell/Ui/ScreenMoveRemap.qml")
    (clone / "ScreenMoveRemap.qml").write_bytes(tar.extractfile(member).read())

bar = clone / "Bar.qml"
src = bar.read_text()
pattern = re.compile(r"^(\s*)api\.(centerSectionRevealHeld|_centerHoverRevealSuppressed) = (.*)$", re.M)
src, n = pattern.subn(lambda m: f'{m.group(1)}if ("{m.group(2)}" in api)\n{m.group(1)}  api.{m.group(2)} = {m.group(3)}', src)
assert n == 2, n
bar.write_text(src)
PY

omarchy-restart-shell
log=$(ls "$XDG_RUNTIME_DIR"/quickshell/by-id/*/log.log)
if grep -E "WARN" "$log"; then
  echo "shell still reports problems" >&2
  exit 1
fi
