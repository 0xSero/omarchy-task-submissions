#!/bin/bash
set -eu
mkdir -p /logs/verifier
cd /app
if python3 -B /tests/check.py; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
