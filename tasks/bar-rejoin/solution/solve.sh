#!/bin/bash
set -eu
cat >/app/bar.cjs <<'JS'
function normalize(rows) {
  const byId = new Map();
  for (const row of rows) {
    if (row && typeof row === 'object' && Number.isSafeInteger(row.id) &&
        row.id > 0 && typeof row.monitor === 'string') {
      byId.set(row.id, row.monitor);
    }
  }
  return byId;
}

module.exports = function bar(read) {
  let homes = {}, epoch = 0, started = 0, lastGood = 0;
  let cache = new Map(), live = null;
  return {
    layout(map) {
      const keys = Object.keys(map);
      if (keys.length === Object.keys(homes).length && keys.every(k => map[k] === homes[k])) return;
      homes = { ...map };
      epoch++;
      cache = new Map();
      live = null;
    },
    cached(rows) { cache = normalize(rows); },
    async refresh() {
      const generation = epoch, request = ++started;
      let rows;
      try { rows = await read(); } catch { return; }
      if (generation !== epoch || request <= lastGood || !Array.isArray(rows)) return;
      live = normalize(rows);
      lastGood = request;
    },
    visitors(name) {
      if (!Object.values(homes).includes(name)) return [];
      const out = [];
      for (const [id, monitor] of live ?? cache) {
        if (monitor === name && homes[Math.floor((id - 1) / 10)] !== name) out.push(id);
      }
      return out.sort((a,b) => a-b);
    }
  };
};
JS
