#!/bin/sh
set -eu
mkdir -p /logs/verifier
reward=0
if python -I -B /tests/check.py; then
    reward=1
fi
printf '%s\n' "$reward" > /logs/verifier/reward.txt
