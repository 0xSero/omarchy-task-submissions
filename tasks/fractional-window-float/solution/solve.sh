#!/bin/bash
set -euo pipefail
install -m 0644 "$(dirname "$0")/workspace-modes.lua" /app/default/hypr/workspace-modes.lua
