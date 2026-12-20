#!/bin/bash
set -euo pipefail
install -m 0755 "$(dirname "$0")/omarchy-sleep-stats" /app/bin/omarchy-sleep-stats
