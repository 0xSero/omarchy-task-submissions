#!/bin/bash
set -u
mkdir -p /logs/verifier
# udev only runs executables; keep the repaired scripts runnable whatever the copy did to modes.
chmod 755 /usr/local/bin/bluetooth-rfkill-guard /home/demo/.local/bin/bluetooth-toggle 2>/dev/null || true
if python3 -I /tests/check.py; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
