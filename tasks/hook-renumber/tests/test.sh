#!/bin/bash
set -eu
mkdir -p /logs/verifier
# A helper can exit successfully before the verifier finishes.
marker=$(mktemp)
trap 'rm -f "$marker"' EXIT
reward=0
if timeout -k 2 30 python -I - "$marker" <<'PYTHON'
import runpy
import sys
from pathlib import Path

marker = Path(sys.argv[1])
runpy.run_path("/tests/check.py")
marker.write_text("complete")
PYTHON
then
  if grep -qx complete "$marker"; then reward=1; fi
fi
echo "$reward" > /logs/verifier/reward.txt
