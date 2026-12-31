#!/bin/bash
# A preloader can request this same thumbnail independently of the menu.
set -eu
source_file=$1
target=$2
exec 9>"$target.lock"
flock 9
[[ -f $target ]] && exit 0
render-preview "$source_file" "$target" 9>&-
