#!/bin/bash
set -eu
mkdir -p /logs/verifier
reward=0
if python3 -I /tests/check.py; then
    reward=1
fi
printf '%s\n' "$reward" > /logs/verifier/reward.txt
