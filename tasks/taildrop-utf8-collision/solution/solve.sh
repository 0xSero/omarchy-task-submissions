#!/bin/bash
set -eu
here=$(cd -- "$(dirname -- "$0")" && pwd)
install -m 0755 "$here/files/omarchy-tailscale-receive" /app/bin/omarchy-tailscale-receive
