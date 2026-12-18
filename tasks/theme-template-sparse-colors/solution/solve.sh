#!/bin/bash
set -euo pipefail

python3 - <<'PY'
from pathlib import Path

p = Path("/app/omarchy/bin/omarchy-theme-set-templates")
text = p.read_text()

old_ref = """resolve_theme_ref() {
  local ref="$1"
  local fallback="${2:-}"

  if [[ -n ${THEME_COLORS[$ref]+_} ]]; then
    REPLY="${THEME_COLORS[$ref]}"
  elif [[ -n $fallback && -n ${THEME_COLORS[$fallback]+_} ]]; then
    REPLY="${THEME_COLORS[$fallback]}"
  elif [[ -n $fallback ]]; then
    REPLY="$fallback"
  else
    REPLY="$ref"
  fi
}

resolve_gradient_color() {
  trim "$1"
  if [[ -n ${THEME_COLORS[$REPLY]+_} ]]; then
    REPLY="${THEME_COLORS[$REPLY]}"
  fi
}"""

new_ref = """resolve_theme_ref() {
  local ref="$1"
  local fallback="${2:-}"

  if [[ -n $ref && -n ${THEME_COLORS[$ref]:-} ]]; then
    REPLY="${THEME_COLORS[$ref]}"
  elif [[ -n $fallback && -n ${THEME_COLORS[$fallback]:-} ]]; then
    REPLY="${THEME_COLORS[$fallback]}"
  elif [[ -n $fallback ]]; then
    REPLY="$fallback"
  else
    REPLY="$ref"
  fi
}

resolve_gradient_color() {
  trim "$1"
  if [[ -n $REPLY && -n ${THEME_COLORS[$REPLY]:-} ]]; then
    REPLY="${THEME_COLORS[$REPLY]}"
  fi
}"""

assert old_ref in text, "Expected resolve_theme_ref/resolve_gradient_color block not found"
p.write_text(text.replace(old_ref, new_ref, 1))
PY

chmod 0755 /app/omarchy/bin/omarchy-theme-set-templates
bash -n /app/omarchy/bin/omarchy-theme-set-templates
