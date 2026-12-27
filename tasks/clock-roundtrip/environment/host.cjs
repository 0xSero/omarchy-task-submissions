'use strict';

// Headless stand-in for the bar. One session, one clock, explicit boundaries
// between a click and its eventual write. Other settings may change in between.
const fs = require('node:fs');
const readline = require('node:readline');
const { plan } = require('./clock.cjs');
const profile = process.argv[2];
const id = 'omarchy.clock';
const pending = [];

function locate() {
  const doc = JSON.parse(fs.readFileSync(profile, 'utf8'));
  for (const row of Object.values(doc.bar.layout)) {
    const i = row.findIndex(widget => widget === id || widget.id === id);
    if (i >= 0) {
      const item = row[i] === id ? { id } : row[i];
      return { doc, row, i, item };
    }
  }
  throw new Error('This replay needs one clock');
}

readline.createInterface({ input: process.stdin }).on('line', line => {
  if (line === 'h' || line === 'v') {
    pending.push(plan(locate().item, line === 'v'));
    console.log('queued');
  } else if (line === 'save' && pending.length) {
    const { doc, row, i, item } = locate();
    row[i] = pending.shift()(item);
    fs.writeFileSync(profile, JSON.stringify(doc, null, 2) + '\n');
    console.log('saved');
  } else {
    throw new Error('Use h, v or save with at least one click pending');
  }
});
