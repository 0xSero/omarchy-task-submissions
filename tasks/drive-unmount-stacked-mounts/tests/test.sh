#!/bin/bash
set -eu
mkdir -p /logs/verifier
if python3 -I -B /tests/check.py; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
