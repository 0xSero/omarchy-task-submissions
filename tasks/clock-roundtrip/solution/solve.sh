#!/bin/bash
set -eu
cat > /app/bar-get <<'LOOKUP'
#!/bin/bash
set -eu
jq -er --arg target "$2" --arg key "$3" '
  first(
    .bar.layout
    | (.left, .centerBegin, .center, .centerEnd, .right, .tray)
    | .[]? | objects | select(.id == $target)
    | .[$key] | values
  )
  | if type == "string" then . else tojson end
' "$1" 2>/dev/null || exit 1
LOOKUP
cat > /app/clock.cjs <<'CLOCK'
'use strict';

const presets = require('./presets.json');

function plan(_snapshot, vertical) {
  const key = vertical ? 'verticalFormat' : 'format';
  return live => {
    const stock = presets[key];
    const alt = live[key + 'Alt'];
    const current = live[key] || stock[0];
    const memory = { ...live._cycle };
    if (!stock.includes(current) && current !== alt) memory[key] = current;
    const ring = [...new Set([...stock, alt, memory[key]].filter(Boolean))];
    const next = ring[(ring.indexOf(current) + 1) % ring.length];
    return { ...live, [key]: next, _cycle: memory };
  };
}

module.exports = { plan };
CLOCK
