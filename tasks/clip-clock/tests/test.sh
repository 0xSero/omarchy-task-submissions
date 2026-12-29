#!/bin/bash
set -eu
mkdir -p /logs/verifier
if python -B /tests/check.py -f; then
    echo 1 > /logs/verifier/reward.txt
else
    echo 0 > /logs/verifier/reward.txt
fi
