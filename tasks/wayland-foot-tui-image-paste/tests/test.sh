#!/bin/bash
set -eu
umask 077
mkdir -p /logs/verifier
chmod 700 /logs/verifier
chmod 700 /tests 2>/dev/null || true
echo 0 > /logs/verifier/reward.txt
chmod 600 /logs/verifier/reward.txt
if env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin HOME=/tmp TMPDIR=/tmp python3 -I -P -B /tests/check.py; then
  echo 1 > /logs/verifier/reward.txt
  chmod 600 /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
  chmod 600 /logs/verifier/reward.txt
fi
