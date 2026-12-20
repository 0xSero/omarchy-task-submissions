#!/bin/bash
set -eu
export LC_ALL=C
for origin in bundled local; do
  for dir in "$1/$origin"/*; do
    file="$dir/manifest.json"
    [[ -d $dir && -f $file ]] || continue
    echo "BEGIN $origin $(basename "$dir")"
    cat "$file"
    echo
    echo END
  done
done
