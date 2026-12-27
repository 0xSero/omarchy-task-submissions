#!/bin/bash
set -eu
mkdir -p /logs/verifier
reward=0
if timeout 48s node /tests/verify.cjs; then
    reward=1
fi
printf '%s\n' "$reward" > /logs/verifier/reward.txt
