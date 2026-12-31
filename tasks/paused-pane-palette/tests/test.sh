#!/bin/sh
set -eu
mkdir -p /logs/verifier
echo 0 > /logs/verifier/reward.txt
cd /app
if go build -o /tmp/worker . && python -I /tests/check.py; then
    echo 1 > /logs/verifier/reward.txt
fi
