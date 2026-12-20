"""Record the menu rebuild's view of the synthetic launcher, including failures."""
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
launcher = root / '.local/share/applications/slack.desktop'
seen = launcher.read_text() if launcher.is_file() else None
refused = (root / 'refuse-index').exists()
with (root / 'index.events').open('a') as out:
    print(json.dumps([seen, not refused]), file=out)
if refused:
    sys.exit(4)
