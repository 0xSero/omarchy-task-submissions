#!/bin/bash
set -euo pipefail
here=$(cd -- "$(dirname -- "$0")" && pwd)

install -m 0644 "$here/files/src/main.c" /app/src/main.c
install -m 0644 "$here/files/src/state.c" /app/src/state.c
install -m 0644 "$here/files/udev/99-alien-lights.rules" /app/udev/99-alien-lights.rules
install -m 0644 "$here/files/plugin/BarWidget.qml" /app/plugin/BarWidget.qml

tmp=$(mktemp -d "${TMPDIR:-/tmp}/alien-lights-solve.XXXXXX")
trap 'rm -rf "$tmp"' EXIT
make -C /app BUILD="$tmp" \
    CFLAGS="-O2 -g -std=c11 -D_GNU_SOURCE -Wall -Wextra -Wpedantic -Werror"
