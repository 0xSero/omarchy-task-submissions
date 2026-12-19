#!/bin/bash
# Absolute paths: the agent's files must not be able to stand in for the grader's tools.
set -eu
/usr/bin/mkdir -p /logs/verifier
if /usr/local/bin/python3 -I /tests/check.py; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
