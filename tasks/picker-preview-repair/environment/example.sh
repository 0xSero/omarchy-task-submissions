#!/bin/bash
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
export XDG_CACHE_HOME="$tmp/cache"
dir="$tmp/Light themes"
mkdir "$dir"
vips black "$dir/Ink.png" 160 90 --bands 3
vips invert "$dir/Ink.png" "$dir/Paper.png"
picker=(python /app/picker.py --print-rows "$dir")
rows=$("${picker[@]}")
printf '%s\n' "$rows"
preview=$(cut -f2 <<<"$rows" | tail -1)
: >"$preview"
"${picker[@]}"
djpeg -outfile /dev/null "$preview"
