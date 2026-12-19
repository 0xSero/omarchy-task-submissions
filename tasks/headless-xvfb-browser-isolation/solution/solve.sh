#!/bin/bash
set -eu
python3 -I - <<'PY'
from pathlib import Path

launcher = Path("/app/bin/omarchy-headless-browser")
text = launcher.read_text()
for old, new in (
    # Xvfb needs no GLX here, and setting it up loads the host's EGL vendor libraries.
    ("-nolisten tcp &", "-nolisten tcp -extension GLX &"),
    # The desktop's scale does not apply to the virtual display.
    ("unset WAYLAND_DISPLAY OZONE_PLATFORM\n",
     "unset WAYLAND_DISPLAY OZONE_PLATFORM GDK_SCALE GDK_DPI_SCALE\n"),
    # An explicit size wins over the window placement saved in the profile.
    ("  --ozone-platform=x11 \\\n",
     '  --ozone-platform=x11 \\\n  --window-size="$width,$height" \\\n'),
):
    assert text.count(old) == 1, old
    text = text.replace(old, new)
launcher.write_text(text)
PY
