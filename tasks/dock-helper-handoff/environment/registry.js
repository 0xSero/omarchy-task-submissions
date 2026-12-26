"use strict";

// A desktop registry snapshot as seen by the running shell.
let previous;

function index(entries) {
  if (previous && previous.size === entries.length) return previous;
  previous = new Map(entries.map(e => [e.id, e]));
  return previous;
}

function makeRegistry(entries, pins) {
  const catalog = index(entries);
  const saved = pins.map(p => p.trim().replace(/\.desktop$/, ""));

  function lookup(appId) {
    if (catalog.has(appId)) return catalog.get(appId);
    return [...catalog.values()].find(e => e.startupWMClass === appId);
  }

  return { saved, catalog, lookup };
}

module.exports = { makeRegistry };
