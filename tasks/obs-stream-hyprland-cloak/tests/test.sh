#!/bin/bash
set -eu
mkdir -p /logs/verifier
if node --experimental-strip-types /tests/check.mjs; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
exit 0
