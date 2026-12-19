#!/bin/bash
set -eu
patch -d "${APP_DIR:-/app}" -p1 < "$(dirname "$0")/fix.patch"
