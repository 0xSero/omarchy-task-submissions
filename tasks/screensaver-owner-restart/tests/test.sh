#!/bin/bash
set -eu
mkdir -p /logs/verifier
if timeout -k 2 50 dbus-run-session -- python3 -I /tests/check.py; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
