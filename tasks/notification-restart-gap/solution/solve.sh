#!/bin/bash
set -eu
here=$(cd -- "$(dirname -- "$0")" && pwd)
install -m 0755 "$here/files/bin/omarchy-notification-send" /app/bin/omarchy-notification-send
install -m 0755 "$here/files/bin/omarchy-restart-shell" /app/bin/omarchy-restart-shell
install -m 0755 "$here/files/bin/omarchy-system-sleep-lock" /app/bin/omarchy-system-sleep-lock
