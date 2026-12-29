#!/bin/bash
set -eu
mkdir -p /logs/verifier
if node /tests/check.mjs; then
    echo 1 > /logs/verifier/reward.txt
else
    echo 0 > /logs/verifier/reward.txt
fi
