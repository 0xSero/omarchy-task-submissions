#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python3 fixture.py "$work/src/omarchy"
status=0
for target in aarch64 x86_64; do
    echo "=== $target ==="
    for name in omarchy omarchy-settings; do
        bash build-package.sh "$PWD/recipes/$name/PKGBUILD" "$target" "$work/src" "$work/$target/$name" "$work/$target/$name-meta"
    done
    runtime="$work/$target/omarchy-meta/depends"
    settings="$work/$target/omarchy-settings"
    echo "Runtime dependencies:"
    cat "$runtime"
    echo "Settings backup paths:"
    cat "$work/$target/omarchy-settings-meta/backup"
    if [[ $target == aarch64 ]]; then
        if grep -Eq '^(limine|limine-mkinitcpio-hook|limine-snapper-sync)$' "$runtime"; then
            echo "ERROR: ARM feed does not provide the requested Limine stack"
            status=1
        fi
        if grep -q btrfs-overlayfs "$settings/etc/mkinitcpio.conf.d/omarchy_hooks.conf" 2>/dev/null; then
            echo "ERROR: Hook 'btrfs-overlayfs' cannot be found"
            status=1
        fi
        if grep -q thunderbolt "$settings/etc/mkinitcpio.conf.d/thunderbolt_module.conf" 2>/dev/null; then
            echo "ERROR: module not found: 'thunderbolt'"
            status=1
        fi
    fi
done
exit "$status"
