import subprocess
import sys

result = subprocess.run(
    ["node", "/tests/check_menu.js"],
    check=False,
)
sys.exit(result.returncode)
