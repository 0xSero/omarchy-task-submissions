"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { install, syncTheme } = require("./edit");

function run(action, home, theme) {
  if (fs.readFileSync(path.join(home, ".omarchy-lab"), "utf8") !== "fixture\n") {
    throw new Error("Expected a synthetic home");
  }
  const names = {
    settings: path.join(home, ".config", "Code", "User", "settings.json"),
    arguments: path.join(home, ".vscode", "argv.json")
  };
  const files = {
    load(key) {
      return fs.existsSync(names[key]) ? fs.readFileSync(names[key], "utf8") : "{}\n";
    },
    save(key, text) {
      fs.mkdirSync(path.dirname(names[key]), { recursive: true });
      fs.writeFileSync(names[key], text);
    }
  };
  if (action === "install") install(files);
  if (theme !== undefined) files.save("settings", syncTheme(files.load("settings"), theme));
}

try {
  run(...process.argv.slice(2));
} catch (e) {
  console.error(e.message);
  process.exitCode = 1;
}
