"use strict";
const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const home = fs.mkdtempSync("/tmp/omarchy lab ");
const settings = path.join(home, ".config/Code/User/settings.json");
const args = path.join(home, ".vscode/argv.json");

try {
  fs.writeFileSync(path.join(home, ".omarchy-lab"), "fixture\n");
  for (const file of [settings, args]) fs.mkdirSync(path.dirname(file), {recursive: true});
  fs.writeFileSync(settings, [
    "{ // synced with my other machine",
    '  "editor.fontSize": 16,',
    '  "[python]": {"update.mode": "manual"},',
    "}", ""
  ].join("\n"));
  fs.writeFileSync(args, '{ "locale": "fr", "password-store": "basic" }\n');
  function show(label) {
    console.log(label, ...[settings, args].map(f => fs.readFileSync(f, "utf8")));
  }
  show("Before");
  const result = spawnSync(process.execPath, [path.join(__dirname, "editor.js"), "install", home, "Nord"], {stdio: "inherit"});
  if (result.status !== 0) throw new Error("Install failed");
  show("After");
} finally {
  fs.rmSync(home, { recursive: true });
}
