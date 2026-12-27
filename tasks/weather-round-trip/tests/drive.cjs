'use strict';

// Run the submitted handler in another process. It receives events, never expected answers.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const createPanel = require('/app/panel.cjs');

const results = [];
for (const scenario of JSON.parse(fs.readFileSync(0, 'utf8'))) {
  const widgets = [createPanel(), createPanel()];
  const snapshots = [];
  const saved = [];
  const originals = structuredClone(scenario);
  for (const [slot, event] of scenario) {
    const shot = widgets[slot](event);
    saved.push(shot);
    snapshots.push(structuredClone(shot));
  }
  assert.deepEqual(scenario, originals, 'An input event was changed');
  assert.deepEqual(saved, snapshots, 'A later call changed a previous snapshot');
  results.push(snapshots);
}
process.stdout.write(JSON.stringify(results));
