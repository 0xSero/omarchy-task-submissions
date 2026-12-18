#!/bin/bash
set -euo pipefail

# limine-update 1.42 reads only /etc/default/limine; the FIND_BOOTLOADERS=yes
# in the deprecated /etc/limine-entry-tool.conf is ignored.
if grep -q '^[[:space:]]*FIND_BOOTLOADERS=' /etc/default/limine; then
  sed -i -E 's/^[[:space:]]*FIND_BOOTLOADERS=.*/FIND_BOOTLOADERS=yes/' /etc/default/limine
else
  echo 'FIND_BOOTLOADERS=yes' >> /etc/default/limine
fi

# Migration 1791898365 adds "quiet: yes" only when no quiet: line exists and
# sets "timeout: 1" only when no uncommented timeout: exists, so explicit
# values survive it. limine-update keeps every line before the first entry.
conf=/boot/limine.conf
sed -i -E 's/^[[:space:]]*quiet:.*/quiet: no/I; s/^[[:space:]]*timeout:.*/timeout: 5/I' "$conf"
grep -Eqi '^[[:space:]]*quiet:' "$conf" || sed -i '1i quiet: no' "$conf"
grep -Eqi '^[[:space:]]*timeout:' "$conf" || sed -i '1i timeout: 5' "$conf"

limine-update
