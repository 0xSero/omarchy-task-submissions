#!/bin/bash
set -eu
mkdir -p /logs/verifier
echo 0 > /logs/verifier/reward.txt
if dbus-run-session -- python -I /tests/check.py; then
    echo 1 > /logs/verifier/reward.txt
fi
