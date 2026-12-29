"""Apply the font picker selection to the Ghostty configuration."""

import json
import re
import sys
from pathlib import Path

from font_stack import families


def switch(config, family):
    text = config.read_text(encoding="utf-8")
    updated = re.sub(r'font-family = ".*"', lambda _: f'font-family = "{family}"', text)
    config.write_text(updated, encoding="utf-8")


if __name__ == "__main__":
    config = Path(sys.argv[1])
    if len(sys.argv) == 3:
        switch(config, sys.argv[2])
    print(json.dumps(families(config)))
