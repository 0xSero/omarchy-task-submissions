'use strict';

const presets = require('./presets.json');

function plan(entry, vertical) {
  const key = vertical ? 'verticalFormat' : 'format';
  const choices = presets[key];
  const current = entry[key] || choices[0];
  const extra = [entry[key + 'Alt'], current].filter(Boolean);
  const ring = Array.from(new Set([...choices, ...extra]));
  const next = ring[(ring.indexOf(current) + 1) % ring.length];
  return () => ({ ...entry, [key]: next });
}

module.exports = { plan };
