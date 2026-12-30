#!/bin/sh
set -eu
mkdir -p /logs/verifier
python -I /tests/check.py
echo 1 > /logs/verifier/reward.txt
