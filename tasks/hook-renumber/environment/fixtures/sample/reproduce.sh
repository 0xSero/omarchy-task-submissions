#!/bin/bash
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
mkdir -p "$work/.config/omarchy/hooks"
cp -R /app/fixtures/sample/hooks/post-update.d "$work/.config/omarchy/hooks/post-update.d"
cp /app/fixtures/sample/receipt.json "$work/receipt.json"
cp /app/fixtures/sample/incoming.json "$work/incoming.json"

/app/bin/omarchy-hook-upgrade "$work/.config/omarchy/hooks/post-update.d" "$work/receipt.json" "$work/incoming.json"
echo "--- post-update.d after upgrade ---"
ls -la "$work/.config/omarchy/hooks/post-update.d"
echo "--- omarchy-hook post-update output ---"
HOME="$work" /app/bin/omarchy-hook post-update
