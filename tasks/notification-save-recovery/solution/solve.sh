#!/bin/bash
set -euo pipefail
install -m 0644 "$(dirname "$0")/Persistence.qml" /app/notification/Persistence.qml
