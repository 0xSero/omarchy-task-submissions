#!/bin/bash
set -eu
python3 - <<'PY'
from pathlib import Path

path = Path("/app/MenuModel.js")
text = path.read_text()
old = '''function stripJsonc(raw) {
  return String(raw || "")
    .replace(/^\\s*\\/\\/[^\\n]*(\\n|$)/gm, "")
    .replace(/,(\\s*[}\\]])/g, "$1")
}'''
new = r'''function stripJsonc(raw) {
  raw = String(raw || "")
  var out = ""
  var i = 0
  var inString = false
  var escape = false
  while (i < raw.length) {
    var c = raw[i]
    if (inString) {
      out += c
      if (escape) escape = false
      else if (c === "\\") escape = true
      else if (c === '"') inString = false
      i++
      continue
    }
    if (c === "/" && raw[i + 1] === "/") {
      while (i < raw.length && raw[i] !== "\n") i++
      continue
    }
    if (c === '"') {
      inString = true
      out += c
      i++
      continue
    }
    if (c === ",") {
      var j = i + 1
      while (j < raw.length && /[ \t\r\n]/.test(raw[j])) j++
      if (raw[j] === "}" || raw[j] === "]") {
        i++
        continue
      }
    }
    out += c
    i++
  }
  return out
}'''
if old not in text:
    raise SystemExit("expected stripJsonc block not found")
path.write_text(text.replace(old, new, 1))
PY
