#!/bin/sh
set -eu
cd /app
cat >edit.js <<'JS'
"use strict";
const { read } = require("./jsonc");

// Keep the final value span for each decoded root key. The lexer has
// already validated the document and hidden comments and whitespace.
function members(tokens) {
  const spans = new Map();
  let i = 1;
  while (i < tokens.length - 1) {
    const key = JSON.parse(tokens[i].raw);
    i += 2; // key and colon
    const start = tokens[i].start;
    let depth = 0;
    do {
      const { raw } = tokens[i++];
      if (raw === "[" || raw === "{") depth++;
      if (raw === "]" || raw === "}") depth--;
    } while (depth > 0);
    spans.set(key, [start, tokens[i - 1].end]);
    if (tokens[i].raw === ",") i++;
  }
  return spans;
}

function edit(text, changes) {
  const { tokens, value } = read(text);
  if (tokens[0].raw !== "{") throw new Error("Expected an object");
  const spans = members(tokens);
  const patches = [];
  const added = [];
  for (const [key, desired, keep] of changes) {
    const literal = JSON.stringify(desired);
    if (!spans.has(key)) {
      added.push(JSON.stringify(key) + ": " + literal);
    } else if (!keep && value[key] !== desired) {
      patches.push([...spans.get(key), literal]);
    }
  }
  if (added.length) {
    const at = tokens[0].end;
    patches.push([at, at, " " + added.join(", ") + (spans.size ? "," : "")]);
  }
  for (const [lo, hi, replacement] of patches.sort((a, b) => b[0] - a[0])) {
    text = text.slice(0, lo) + replacement + text.slice(hi);
  }
  return text;
}
module.exports = { edit };
JS
cat >editor.js <<'JS'
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { edit } = require("./edit");

function prepare(file, changes) {
  // A dangling link has an lstat result but cannot be followed by stat.
  const present = fs.lstatSync(file, { throwIfNoEntry: false });
  const stat = present ? fs.statSync(file, { bigint: true }) : null;
  const before = stat ? fs.readFileSync(file, "utf8") : "{}\n";
  return { file, stat, before, after: edit(before, changes) };
}

function run(action, home, theme) {
  if (fs.readFileSync(path.join(home, ".omarchy-lab"), "utf8") !== "fixture\n") {
    throw new Error("Expected a synthetic home");
  }
  const updates = [];
  if (action === "install") updates.push(["update.mode", "none"]);
  if (theme !== undefined) updates.push(["workbench.colorTheme", theme]);
  const settings = prepare(path.join(home, ".config/Code/User/settings.json"), updates);
  const plan = [settings];
  if (action === "install") {
    const args = prepare(path.join(home, ".vscode/argv.json"), [
      ["password-store", "gnome-libsecret", true]
    ]);
    if (args.stat && settings.stat && args.stat.dev === settings.stat.dev &&
        args.stat.ino === settings.stat.ino) {
      throw new Error("Settings and arguments share a file");
    }
    plan.push(args);
  }
  for (const { file, before, after } of plan) {
    if (before === after) continue;
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, after);
  }
}

try {
  run(...process.argv.slice(2));
} catch (e) {
  console.error(e.message);
  process.exitCode = 1;
}
JS
