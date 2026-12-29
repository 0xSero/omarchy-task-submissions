#!/bin/bash
set -eu
mkdir -p /logs/verifier
score=/logs/verifier/reward.txt
echo 0 > "$score"
python -I /tests/check.py /app "$score" || echo 0 > "$score"
