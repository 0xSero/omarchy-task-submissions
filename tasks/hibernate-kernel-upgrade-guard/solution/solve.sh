#!/bin/bash
set -eu
here=$(cd -- "$(dirname -- "$0")" && pwd)
install -m 0755 "$here/files/bin/omarchy-hibernation-available" /app/bin/omarchy-hibernation-available
install -m 0755 "$here/files/bin/omarchy-hibernation-setup" /app/bin/omarchy-hibernation-setup
install -m 0755 "$here/files/bin/omarchy-hibernation-remove" /app/bin/omarchy-hibernation-remove
install -m 0755 "$here/files/bin/omarchy-hibernation-kernel-guard" /app/bin/omarchy-hibernation-kernel-guard
install -m 0644 "$here/files/default/libalpm/hooks/90-omarchy-hibernation-kernel.hook" /app/default/libalpm/hooks/90-omarchy-hibernation-kernel.hook
install -m 0755 "$here/files/migrations/1797565506.sh" /app/migrations/1797565506.sh
