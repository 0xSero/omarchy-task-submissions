#!/bin/bash
set -euo pipefail
cd /app
patch --batch --forward -p1 < "$(dirname -- "$0")/repair.patch"
