#!/bin/bash
set -eu
here=$(cd -- "$(dirname -- "$0")" && pwd)
install -m 0755 "$here/files/omarchy-sudo-passwordless" /app/bin/omarchy-sudo-passwordless
install -m 0644 "$here/files/omarchy-nopasswd-sudo.conf" /app/etc/tmpfiles.d/omarchy-nopasswd-sudo.conf
