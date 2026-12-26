"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const { read } = require("/app/jsonc");

const settings = ".config/Code/User/settings.json";
const args = ".vscode/argv.json";
const marker = ".omarchy-lab";
const update = "update.mode", themeKey = "workbench.colorTheme", store = "password-store";
const north = 'North // "Ice" & 雪 \\ v2';
const south = "🫖 /* dusk */ | $HOME";
// The goal is a lossless edit, not a particular indentation or insertion point.
// Recover member boundaries from commas at depth one. Compare original member
// text and intervening comments independently of the parsed effective settings.
function document(text) {
  const { value, tokens } = read(text);
  assert.equal(tokens[0].raw, "{");
  const events = [];
  const gap = s => {
    for (const comment of s.match(/\/\/[^\r\n]*|\/\*[\s\S]*?\*\//g) || []) {
      events.push({ comment });
    }
  };
  let from = 1, cursor = tokens[0].end, depth = 1;
  gap(text.slice(0, tokens[0].start));
  for (let i = 1; i < tokens.length; i++) {
    const raw = tokens[i].raw;
    if (depth === 1 && (raw === "," || raw === "}")) {
      if (i !== from) {
        const key = tokens[from];
        gap(text.slice(cursor, key.start));
        cursor = tokens[i - 1].end;
        events.push({
          name: JSON.parse(key.raw),
          prefix: text.slice(key.start, tokens[from + 2].start),
          literal: text.slice(tokens[from + 2].start, cursor)
        });
      }
      from = i + 1;
    }
    if (raw === "{" || raw === "[") depth++;
    if (raw === "}" || raw === "]") depth--;
  }
  gap(text.slice(cursor));
  return { value, events };
}

function verifyEdit(old, text, changes) {
  const source = document(old ?? "{}");
  const result = document(text);
  const expected = { ...source.value, ...changes };
  assert.deepEqual(result.value, expected, "effective values");
  if (old === undefined) {
    assert.equal(result.events.filter(e => e.name !== undefined).length, Object.keys(expected).length);
    return;
  }
  assert.equal(text.startsWith("\ufeff"), old.startsWith("\ufeff"), "BOM");
  const newline = old.match(/\r?\n/)?.[0];
  if (newline) {
    for (const br of text.match(/\r?\n/g) || []) assert.equal(br, newline, "EOL");
  }
  const inserted = new Set();
  for (const [key, next] of Object.entries(changes)) {
    if (!Object.hasOwn(source.value, key)) {
      assert.equal(result.events.filter(e => e.name === key).length, 1, "duplicate insert");
      inserted.add(key);
    } else if (source.value[key] !== next) {
      // Only this value span may change. Check the decoded result above.
      for (const trace of [source, result]) {
        const last = trace.events.findLast(e => e.name === key);
        assert.ok(last);
        last.literal = null;
      }
    }
  }
  assert.deepEqual(result.events.filter(e => !inserted.has(e.name)), source.events,
    "unrelated member bytes, duplicated key or comment order");
}

// Backdate files so a blind rewrite is visible even on a coarse clock.
function put(home, name, text) {
  const file = path.join(home, name);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text, { mode: 0o600 });
  fs.utimesSync(file, 946684800, 946684800);
}

function snapshot(root) {
  const entries = new Map();
  function walk(rel) {
    for (const leaf of fs.readdirSync(path.join(root, rel)).sort()) {
      const name = path.join(rel, leaf);
      const file = path.join(root, name);
      const st = fs.lstatSync(file, { bigint: true });
      if (st.isDirectory()) {
        entries.set(name, { dir: true });
        walk(name);
      } else {
        const meta = { ino: st.ino, time: st.mtimeNs, mode: st.mode };
        if (st.isSymbolicLink()) entries.set(name, { ...meta, link: fs.readlinkSync(file) });
        else {
          assert.ok(st.isFile());
          entries.set(name, { ...meta, text: fs.readFileSync(file, "utf8") });
        }
      }
    }
  }
  walk("");
  return entries;
}

let commands = 0;
function invoke(home, action, theme, valid = true) {
  const before = snapshot(home);
  const files = [settings];
  if (action === "install") files.push(args);
  const paths = files.map(name => {
    const file = path.join(home, name);
    return fs.existsSync(file) ? path.relative(home, fs.realpathSync(file)) : name;
  });
  const cmd = ["/app/editor.js", action, home];
  if (theme !== undefined) cmd.push(theme);
  const proc = spawnSync(process.execPath, cmd, {
    timeout: 3000, encoding: "utf8", cwd: "/", env: { PATH: process.env.PATH }
  });
  commands++;
  assert.ifError(proc.error);
  assert.equal(proc.signal, null);
  const after = snapshot(home);
  if (!valid) {
    assert.notEqual(proc.status, 0, "invalid input accepted");
    assert.deepEqual(after, before, "partial change on failure");
    return;
  }
  assert.equal(proc.status, 0, (proc.stderr || "command failed").slice(0, 180));
  const remaining = new Map(after);
  for (const [index, key] of paths.entries()) {
    const orig = before.get(key);
    const current = after.get(key);
    assert.equal(typeof current?.text, "string", "missing file or replaced link");
    const value = orig ? read(orig.text).value : {};
    const changes = {};
    if (files[index] === settings) {
      if (action === "install") changes[update] = "none";
      if (theme !== undefined) changes[themeKey] = theme;
    } else if (!Object.hasOwn(value, store)) {
      changes[store] = "gnome-libsecret";
    }
    verifyEdit(orig?.text, current.text, changes);
    if (orig) {
      assert.equal(current.mode, orig.mode, "mode changed");
      if (Object.entries(changes).every(([k, v]) => value[k] === v)) {
        assert.deepEqual(current, orig, "unchanged file rewritten");
      }
      remaining.set(key, orig);
    } else {
      remaining.delete(key);
      for (let dir = path.dirname(key); dir !== "."; dir = path.dirname(dir)) {
        if (!before.has(dir)) remaining.delete(dir);
      }
    }
  }
  assert.deepEqual(remaining, before, "extra file, replaced link or unrelated change");
}

let cases = 0;
function trial(label, fn, extraFiles = true) {
  const home = fs.realpathSync(fs.mkdtempSync("/tmp/Omarchy settings "));
  try {
    put(home, marker, "fixture\n");
    if (extraFiles) {
      put(home, ".config/Code/User/profiles/demo/settings.json", '{"untouched":1}');
      put(home, ".vscode/argv.json.bak", "recovery copy");
    }
    fn(home);
    cases++;
  } catch (err) {
    console.error("Failed:", label);
    throw err;
  } finally {
    fs.rmSync(home, { recursive: true, force: true });
  }
}

function linked(home, name, target, text) {
  const file = path.join(home, name);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  if (text !== undefined) put(home, target, text);
  fs.symlinkSync(path.relative(path.dirname(file), path.join(home, target)), file);
}

// Deterministic variations of member order, nesting, separators, and links.
function fixture(seed, props) {
  const nl = seed & 1 ? "\r\n" : "\n";
  const offset = seed % props.length;
  const fields = props.slice(offset).concat(props.slice(0, offset));
  return (seed & 2 ? "\ufeff" : "") + [
    '/* { "update.mode": "decoy" } */',
    '{ // profile ' + seed,
    fields.map((v, i) => "  " + v + (i + 1 < fields.length || seed & 4 ? "," : "") +
      " // line " + i).join(nl),
    '} /* keep me */', ''
  ].join(nl);
}

for (let seed = 0; seed < 24; seed++) {
  trial("profile " + seed, home => {
    const prefs = [
      '"[python]": {"update.mode": "manual", "workbench.colorTheme":"local",}',
      '"window.title": "}, // 🍊 \\"update.mode\\" /* */"',
      '"sync.ignoredSettings" : ["password-store", {"x": [1, 2,],},]',
      '"number" : 9007199254740993',
      '"url": "https://example.invalid//' + seed + '"'
    ];
    if (seed % 3 !== 0) prefs.push('"update.mode" /* earlier */ : "manual"');
    if (seed % 3 === 2) prefs.push('"update\\u002emode": /* managed */ {"old":[1,2]}');
    if (seed & 1) prefs.push('"workbench.colorTheme" : "old"');
    if (seed % 5 === 0) prefs.push('"workbench\\u002ecolorTheme" : null');
    const flags = ['"locale": "fr"', '"other": [{"password-store":"nested"}]'];
    if (seed % 4) flags.push('"password\\u002dstore" : ' + ['null','"basic"','false','""'][seed % 4]);
    const s = fixture(seed, prefs), a = fixture(23 - seed, flags);
    if (seed & 4) linked(home, settings, "My dots/Code profile", s);
    else put(home, settings, s);
    if (seed & 8) linked(home, args, "My dots/argv", a);
    else put(home, args, a);
    const name = seed % 3 ? north : undefined;
    invoke(home, "install", name);
    invoke(home, "install", name);
    invoke(home, "theme", south);
    invoke(home, "install", south);
  });
}

for (const mode of ["install", "theme"]) trial("fresh " + mode, home => {
  invoke(home, mode, north);
  invoke(home, "install");
}, false);
trial("user edits between installs", home => {
  put(home, settings, '{"editor.fontSize": 22}\n');
  invoke(home, "install", north);
  put(home, settings, '{"update.mode": "manual", "editor.fontSize": 14, "workbench.colorTheme": "Day"}');
  put(home, args, '{ "password-store": "basic", "password\\u002dstore": null, "locale": "it" }');
  invoke(home, "install");
  invoke(home, "theme", 'A "quoted" \\ path');
});
trial("restore arguments first", home => {
  linked(home, args, "repo/argv", '{"password-store": "basic", "locale": "de" }');
  invoke(home, "install", "Grid");
}, false);
trial("winning key is already right", home => {
  put(home, settings, '{"update.mode":"manual", "update\\u002emode":"none", "workbench.colorTheme": "Mine"}');
  invoke(home, "install");
});
trial("missing flag and malformed settings", home => {
  put(home, args, '{"locale":"es"}');
  put(home, settings, '{"editor.fontSize": 18');
  invoke(home, "install", north, false);
});
trial("malformed flags with good settings", home => {
  put(home, settings, '{"editor.fontSize": 16}');
  put(home, args, '{"locale": }');
  invoke(home, "install", south, false);
});
trial("empty with comments", home => {
  put(home, settings, "\ufeff{ /* empty */ }\r\n");
  put(home, args, "{// {} ,\n}\n");
  invoke(home, "install", north);
});
trial("nothing to change", home => {
  put(home, settings, '{"update.mode":"none","workbench.colorTheme":"ok"}');
  put(home, args, '{"password-store":null}');
  invoke(home, "install", "ok");
});
trial("settings only", home => {
  put(home, args, '{"broken"');
  invoke(home, "theme", south);
});
for (const file of [args, settings]) {
  for (const broken of ["", '{"oops":', '{"x":1,,}', 'null', '["x"]', '{/*']) {
    trial("invalid " + file + " / " + broken, home => {
      put(home, file, broken);
      invoke(home, "install", north, false);
    });
  }
  trial("dangling " + file, home => {
    linked(home, file, "My dots/dangling");
    invoke(home, "install", south, false);
  });
}
for (const hard of [false, true]) trial("alias " + hard, home => {
  put(home, settings, "{}");
  if (hard) fs.linkSync(path.join(home, settings), path.join(home, args));
  else linked(home, args, settings);
  invoke(home, "install", south, false);
});
trial("invalid theme input", home => {
  put(home, settings, "[]");
  invoke(home, "theme", north, false);
});
trial("wrong home", home => {
  put(home, marker, "not a fixture");
  invoke(home, "install", north, false);
});

console.log("OK:", cases, "profiles,", commands, "CLI calls");
