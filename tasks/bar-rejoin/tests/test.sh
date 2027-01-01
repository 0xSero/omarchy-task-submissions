#!/bin/bash
set -eu
mkdir -p /logs/verifier
if timeout 25 node --unhandled-rejections=strict /tests/check.cjs; then
  echo 1 >/logs/verifier/reward.txt
else
  echo 0 >/logs/verifier/reward.txt
fi
