#!/bin/bash
set -eu
cd /app

cat >registry.js <<'JS'
"use strict";

function makeRegistry(entries, pins) {
  // Rebuild from one coherent snapshot. Either list can be replaced in place.
  const saved = pins.map(p => p.trim().replace(/\.desktop$/, "")).filter(Boolean);
  const direct = new Set(saved);
  const visible = new Map();
  const claims = new Map();

  for (const entry of entries) {
    if (entry.noDisplay) continue;
    visible.set(entry.id, entry);
    const key = entry.startupWMClass;
    if (key) {
      if (!claims.has(key)) claims.set(key, []);
      claims.get(key).push(entry);
    }
  }

  function lookup(appId) {
    if (!appId) return;
    if (visible.has(appId)) return visible.get(appId);
    const candidates = claims.get(appId) || [];
    if (candidates.length === 1) return candidates[0];
    const preferred = candidates.filter(entry => direct.has(entry.id));
    if (preferred.length === 1) return preferred[0];
  }

  return { saved, lookup };
}

module.exports = { makeRegistry };
JS

# Resolve old pins in exactly the same namespace as live windows.
sed -i '
  s/{ saved, catalog, lookup }/{ saved, lookup }/
  /for (const key of saved) {/,/^  }/c\
  for (const alias of saved) {\
    const entry = lookup(alias);\
    if (!entry || tiles.has(entry.id)) continue;\
    tiles.set(entry.id, { key: entry.id, pinned: true, members: [] });\
  }
' dock.js
