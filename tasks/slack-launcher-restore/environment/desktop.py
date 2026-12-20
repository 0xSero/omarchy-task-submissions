import sys
from pathlib import Path

text = Path(sys.argv[1]).read_text()
sys.exit(0 if 'Exec=omarchy-launch-slack' in text else 1)
