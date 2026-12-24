#!/bin/bash
set -eu
mkdir -p /logs/verifier
NONCE="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')"
OUT="$(mktemp)"
trap 'rm -f "$OUT"' EXIT
if python -I /tests/check.py --sentinel-file "$OUT" --sentinel "$NONCE" && [ "$(cat "$OUT")" = "$NONCE" ]; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
