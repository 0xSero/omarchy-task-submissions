import json
import sys
from pathlib import Path

import settings

HOME = Path.home()
STATE = HOME / '.local/state/omarchy'
CODEX = HOME / '.codex/config.toml'
PI = HOME / '.pi/agent/settings.json'
PALETTE = STATE / 'current/theme/pi.json'
GENERATED = PI.parent / 'themes/omarchy-system.json'
OBSOLETE = PI.parent / 'extensions/omarchy-system-theme.ts'


def run(action):
    marker = STATE / 'activated/all'
    if marker.exists() and action == 'activate':
        return
    if CODEX.parent.is_dir():
        settings.codex(CODEX)
    if PI.parent.is_dir():
        OBSOLETE.unlink(missing_ok=True)
        settings.publish(GENERATED, PALETTE.read_bytes())
        settings.pi(PI)
    if action == 'activate':
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()


if __name__ == '__main__':
    run(sys.argv[1])
