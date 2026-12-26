"use strict";

const { makeRegistry } = require("./registry");

function onClick(key, members, frame) {
  const priority = w => w.minimized ? 1 : w.workspaceId === frame.current ? 0 : 2;
  const eligible = members.filter(w => {
    if (w.minimized || frame.mode === "cycle") return true;
    return frame.mode === "workspace" && w.workspaceId === frame.current;
  }).sort((a, b) => priority(a) - priority(b));
  if (eligible.length === 0) return ["launch", key];
  const next = (eligible.findIndex(w => w.active) + 1) % eligible.length;
  const target = eligible[next];
  return [target.minimized ? "restore" : "focus", target.address];
}

function render(frame) {
  const { saved, catalog, lookup } = makeRegistry(frame.entries, frame.pins);
  const tiles = new Map();
  for (const key of saved) {
    if (catalog.has(key)) tiles.set(key, { key, pinned: true, members: [] });
  }
  for (const window of frame.windows) {
    if (!window.appId) continue;
    const entry = lookup(window.appId);
    const minimized = window.workspaceName === "special:minimized";
    if (!minimized && (!entry || entry.noDisplay || window.workspaceId < 1)) continue;
    const key = entry ? entry.id : window.appId;
    if (!tiles.has(key)) tiles.set(key, { key, pinned: false, members: [] });
    tiles.get(key).members.push({ ...window, minimized });
  }
  return [...tiles.values()].map(({ key, pinned, members }) => ({
    key, pinned, windows: members.map(w => w.address), action: onClick(key, members, frame)
  }));
}

module.exports = { render };
