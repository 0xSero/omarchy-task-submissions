#!/bin/bash
set -eu
log_dir="${LOG_DIR:-/logs/verifier}"
mkdir -p "$log_dir"
if python -I -B "$(dirname "$0")/check.py"; then
    echo 1 > "$log_dir/reward.txt"
else
    echo 0 > "$log_dir/reward.txt"
fi
