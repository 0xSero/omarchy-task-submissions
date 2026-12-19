#!/bin/bash
set -eu
mkdir -p /logs/verifier
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp /app/src/LinuxDMABUF.cpp "$work/"
if g++ -std=c++17 -Wall -Wextra -Werror -I /tests "$work/LinuxDMABUF.cpp" /tests/check.cpp -o "$work/check" && "$work/check"; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
