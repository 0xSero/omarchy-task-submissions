"use strict";
const { read } = require("./jsonc");

// The theme step used to be a separate command.
function syncTheme(text, theme) {
  const { value } = read(text);
  value["workbench.colorTheme"] = theme;
  return JSON.stringify(value, null, 2) + "\n";
}

function install(files) {
  files.save("arguments", '{\n  "password-store": "gnome-libsecret"\n}\n');
  files.save("settings", '{\n  "update.mode": "none"\n}\n');
}

module.exports = { syncTheme, install };
