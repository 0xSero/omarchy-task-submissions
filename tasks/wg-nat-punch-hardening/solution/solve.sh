#!/bin/bash
set -eu
DIR="$(cd "$(dirname "$0")" && pwd)"
install -m 0644 "$DIR/wg_punch.py" /app/wg_punch.py
install -m 0755 "$DIR/ops-sync" /app/ops-sync
install -m 0644 "$DIR/user.rules.mock" /etc/ufw/user.rules.mock
