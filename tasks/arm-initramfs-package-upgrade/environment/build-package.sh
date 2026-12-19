#!/bin/bash
# Source the reduced recipes as makepkg would, then stage the package.
set -eo pipefail
recipe=$1
CARCH=$2
srcdir=$3
pkgdir=$4
metadata=$5
mkdir -p "$pkgdir" "$metadata"
source "$recipe"
target_depends="depends_$CARCH"
# Bash indirect array expansion: the effective target-specific dependencies
# are combined with the common dependencies.
target_array="${target_depends}[@]"
printf '%s\n' "${depends[@]}" "${!target_array}" | sed '/^$/d' > "$metadata/depends"
printf '%s\n' "${backup[@]}" | sed '/^$/d' > "$metadata/backup"
package
