#!/bin/bash
set -euo pipefail
# vpnagentd/vpnui need libxml2.so.2; libxml2 >= 2.14 ships libxml2.so.16.
# libxml2-legacy provides the old soname next to the current libxml2.
pacman -U /var/cache/pacman/pkg/libxml2-legacy-2.13.8-2
/opt/cisco/secureclient/bin/vpnagentd --check
