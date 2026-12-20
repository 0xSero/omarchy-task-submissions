#!/bin/bash
set -euo pipefail
umask 077
mkdir -p /logs/verifier
chown root:root /logs/verifier /tests
chmod 0700 /logs/verifier /tests
printf '0\n' > /logs/verifier/reward.txt
if /usr/bin/env python3 -I -B /tests/check.py; then
  printf '1\n' > /logs/verifier/reward.txt
fi
