#!/bin/bash
# Shared helpers for drmcru boot transactions.

BACKUP_SUFFIX=".drmcru.$$.bak"

die() {
  echo "[ERR] $*" >&2
  exit 1
}

backup_file() {
  local file="$1"
  local previous
  for previous in "${BACKUP_ORIGINALS[@]:-}" "${NEW_PATHS[@]:-}"; do
    [[ -n $previous && $previous == "$file" ]] && return 0
  done
  if [[ -e $file ]]; then
    cp -a -- "$file" "${file}${BACKUP_SUFFIX}"
    BACKUP_ORIGINALS+=("$file")
    BACKUP_PATHS+=("${file}${BACKUP_SUFFIX}")
  else
    NEW_PATHS+=("$file")
  fi
}

# Bug: misses prefix collisions (DP-1 vs DP-10), duplicate connectors across
# multiple cards, path traversal in firmware paths, and missing-connector checks.
check_mapping() {
  local mapping="$1"
  local name file matches=0 path other
  name="${mapping%%:*}"
  file="${mapping#*:}"
  [[ $mapping == "$file" ]] && name=""
  [[ -n $file ]] || die "Empty firmware mapping"

  if [[ -n $name ]]; then
    for path in "$DRM_ROOT"/card*-*/status; do
      [[ -e $path ]] || continue
      other="${path%/status}"
      other="${other##*/}"
      other="${other#*-}"
      if [[ $other == "$name"* ]]; then
        matches=$((matches + 1))
      fi
    done
    if [[ $OPERATION == add && $name == "$CONNECTOR" ]]; then
      (( matches >= 1 )) || die "Connector $name is not available"
    fi
  fi
}
