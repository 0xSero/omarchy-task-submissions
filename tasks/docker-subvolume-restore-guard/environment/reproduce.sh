#!/bin/bash
set -eu
cd "$(dirname "$0")"
export PATH="$PWD/bin:$PATH"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cp -a fixtures/sample/. "$work/"
export TOP="$work/top" OMARCHY_BTRFS_STATE="$work/state.json"
export ROOT="$TOP/@"
db='var/lib/docker/volumes/orders db/_data/base/orders'
printf 'Before migration: '
cat "$ROOT/$db"
omarchy-docker-subvol-migrate
omarchy-boot-sync restore-stage 12 20261219090000
staged="$TOP/@restore-20261219090000"
printf 'Staged system: '
cat "$staged/etc/os-release"
printf 'Staged database (expect order 1042): '
cat "$staged/$db"
btrfs subvolume list "$TOP"
