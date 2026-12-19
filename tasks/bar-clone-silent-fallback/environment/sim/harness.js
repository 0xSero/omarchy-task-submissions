// JavaScript side of the headless Quickshell stand-in (see qs_sim.py).
//
// Runs the active bar's QML JavaScript with QML-like scoping: unqualified
// names resolve to the document's ids, then the root object's properties and
// functions, then JS globals. Objects created from QML types accept only the
// properties their QML file declares; anything else throws, as on a QObject.
// Deliberately not strict mode: QML scoping is emulated with `with`.

const vm = require("vm");
const fs = require("fs");

const input = JSON.parse(fs.readFileSync(0, "utf8"));
const warnings = [];
const BINDING = Symbol("binding");
const META = new WeakMap();

function makeStub(name) {
  const fn = function () {};
  return new Proxy(fn, {
    get(t, k) {
      if (k === Symbol.toPrimitive) return () => "";
      if (k === "toString" || k === "valueOf") return () => "";
      if (typeof k === "symbol") return undefined;
      return makeStub(name + "." + String(k));
    },
    apply() { return makeStub(name + "()"); },
    construct() { return makeStub("new " + name); },
    set() { return true; },
    has() { return true; },
  });
}

const ctx = vm.createContext({
  Qt: {
    binding(fn) { return { [BINDING]: fn }; },
    rgba(r, g, b, a) { return `rgba(${r},${g},${b},${a})`; },
    darker(c) { return c; },
    lighter(c) { return c; },
    alpha(c) { return c; },
    callLater(fn, ...args) { fn(...args); },
    platform: { os: "linux" },
  },
  Quickshell: {
    env(name) { return name === "XDG_RUNTIME_DIR" ? "/run/user/1000" : ""; },
    screens: [{ name: "eDP-1", x: 0, y: 0, width: 1920, height: 1200 }],
    execDetached() {},
  },
  Text: {
    AutoText: "AutoText", PlainText: "PlainText", RichText: "RichText", StyledText: "StyledText",
    MarkdownText: "MarkdownText", AlignLeft: 1, AlignRight: 2, AlignHCenter: 4, AlignTop: 32,
    AlignBottom: 64, AlignVCenter: 128, ElideNone: 0, ElideRight: 3, NoWrap: 0, WordWrap: 1, Wrap: 4,
  },
  console: { log() {}, info() {}, debug() {}, warn(...a) { warnings.push(a.join(" ")); }, error(...a) { warnings.push(a.join(" ")); } },
});
const innerGlobal = vm.runInContext("globalThis", ctx);

function location(e) {
  const stack = String((e && e.stack) || "");
  const m = stack.match(/(qs:\/\/[^\s:()]+):(\d+)/);
  return m ? `${m[1]}[${m[2]}:-1]` : "qs:///usr/share/omarchy/shell/shell.qml[-1:-1]";
}

function warn(e, suffix) {
  const name = e && e.name ? e.name : "Error";
  const msg = e && e.message !== undefined ? e.message : String(e);
  warnings.push(`${location(e)}: ${name}: ${msg}${suffix || ""}`);
}

function compile(scope, file, line, wrapped) {
  const script = new vm.Script(wrapped, { filename: "qs://" + file, lineOffset: line - 1 });
  return script.runInContext(ctx)(scope);
}

function compileFunction(scope, file, f) {
  return compile(scope, file, f.line, "(function (__scope) { with (__scope) { return (" + f.text + "\n); } })");
}

function compileExpression(scope, file, e) {
  const text = e.text.trim();
  if (text.startsWith("{")) {
    return compile(scope, file, e.line, "(function (__scope) { with (__scope) { return function () " + e.text + "\n; } })");
  }
  return compile(scope, file, e.line, "(function (__scope) { with (__scope) { return function () { return (" + e.text + "\n); }; } })");
}

function compileHandler(scope, file, h) {
  return compile(scope, file, h.line, "(function (__scope) { with (__scope) { return function () { " + h.text + "\n; }; } })");
}

function defaultFor(type) {
  if (type === "bool") return false;
  if (["int", "real", "double", "number"].includes(type)) return 0;
  if (["string", "url"].includes(type)) return "";
  if (type === "color") return "transparent";
  if (type.startsWith("list")) return [];
  return undefined;
}

class RequiredMissing extends Error {}

// Instantiate a QML document's root object. Returns the proxy.
function makeInstance(spec, initial) {
  const chain = [];
  for (let s = spec; s; s = s.baseSpec) chain.unshift(s);
  const declared = new Map();
  const fns = {};
  const handlers = {};
  const store = {};
  const meta = { file: spec.file, assigned: [], bound: [] };
  let initialized = false;
  let self = null;

  function assign(k, v) {
    if (!declared.has(k)) throw new Error(`Cannot assign to non-existent property "${k}"`);
    const d = declared.get(k);
    if (d.readonly && initialized) throw new TypeError(`Cannot assign to read-only property "${k}"`);
    if (v && typeof v === "object" && v[BINDING]) {
      meta.bound.push(k);
      try { v = v[BINDING](); } catch (e) { v = undefined; }
    }
    store[k] = v;
    if (initialized) meta.assigned.push(k);
    const h = handlers["on" + k[0].toUpperCase() + k.slice(1) + "Changed"];
    if (h && initialized) {
      try { h(); } catch (e) { warn(e); }
    }
  }

  self = new Proxy({}, {
    get(t, k) {
      if (typeof k === "symbol") return undefined;
      if (Object.prototype.hasOwnProperty.call(fns, k)) return fns[k];
      if (declared.has(k)) return store[k];
      if (k === "toString") return () => `${spec.base}_QMLTYPE`;
      if (k === "hasOwnProperty") return (n) => declared.has(n) || Object.prototype.hasOwnProperty.call(fns, n);
      return undefined;
    },
    set(t, k, v) { assign(k, v); return true; },
    has(t, k) { return declared.has(k) || Object.prototype.hasOwnProperty.call(fns, k); },
    getOwnPropertyDescriptor(t, k) {
      if (!declared.has(k)) return undefined;
      return { value: store[k], writable: !declared.get(k).readonly, enumerable: true, configurable: true };
    },
    ownKeys() { return [...declared.keys()]; },
    defineProperty() { return false; },
    deleteProperty() { return false; },
  });
  META.set(self, meta);

  const levels = chain.map((s) => {
    const ids = {};
    for (const [id, e] of Object.entries(s.ids || {})) {
      if (e.kind === "root") ids[id] = self;
      else if (e.kind === "component") {
        ids[id] = {
          createObject(parent, init) {
            try { return makeInstance(e.spec, init || {}); } catch (err) {
              if (err instanceof RequiredMissing) { warnings.push(`qs://${e.spec.file}[-1:-1]: ${err.message}`); return null; }
              throw err;
            }
          },
        };
      } else ids[id] = makeStub(id);
    }
    const scope = new Proxy({}, {
      has(t, k) {
        if (typeof k !== "string") return false;
        if (k in ids || declared.has(k) || Object.prototype.hasOwnProperty.call(fns, k)) return true;
        return /^[A-Z]/.test(k) && !(k in innerGlobal);
      },
      get(t, k) {
        if (k === Symbol.unscopables || typeof k !== "string") return undefined;
        if (k in ids) return ids[k];
        if (declared.has(k) || Object.prototype.hasOwnProperty.call(fns, k)) return self[k];
        return makeStub(k);
      },
      set(t, k, v) {
        if (k in ids) throw new TypeError(`Invalid write to id "${k}"`);
        self[k] = v;
        return true;
      },
    });
    return { s, ids, scope };
  });

  for (const { s, scope } of levels) {
    for (const p of s.props) {
      declared.set(p.name, p);
      store[p.name] = defaultFor(p.type);
    }
    for (const f of s.functions) fns[f.name] = compileFunction(scope, s.file, f);
    for (const h of s.handlers) handlers[h.name] = compileHandler(scope, s.file, h);
  }
  // Property initialisers and root bindings. QML re-evaluates bindings when
  // their inputs change; here they are re-run after each outside write.
  const explicit = new Set(Object.keys(initial || {}));
  function reevaluate() {
    for (let pass = 0; pass < 2; pass++) {
      for (const { s, scope } of levels) {
        for (const p of s.props) {
          if (!p.init || explicit.has(p.name) || meta.assigned.includes(p.name)) continue;
          try { store[p.name] = compileExpression(scope, s.file, p.init)(); } catch (e) { /* keep default */ }
        }
        for (const b of s.bindings || []) {
          if (!declared.has(b.name) || explicit.has(b.name) || meta.assigned.includes(b.name)) continue;
          try { store[b.name] = compileExpression(scope, s.file, b)(); } catch (e) { /* keep default */ }
        }
      }
    }
  }
  for (const [k, v] of Object.entries(initial || {})) {
    if (declared.has(k)) store[k] = v;
  }
  reevaluate();
  meta.reevaluate = reevaluate;
  for (const [name, p] of declared) {
    if (p.required && !(initial && name in initial)) throw new RequiredMissing(`Required property ${name} was not initialized`);
  }
  initialized = true;
  meta.levels = levels;
  return self;
}

// Compile everything up front: a JavaScript syntax error stops the document
// from loading at all.
function syntaxCheck(spec) {
  const dummy = new Proxy({}, { has() { return false; } });
  for (let s = spec; s; s = s.baseSpec) {
    const items = [];
    for (const f of s.functions) items.push(() => compileFunction(dummy, s.file, f));
    for (const h of s.handlers) items.push(() => compileHandler(dummy, s.file, h));
    for (const p of s.props) if (p.init) items.push(() => compileExpression(dummy, s.file, p.init));
    for (const b of s.bindings || []) items.push(() => compileExpression(dummy, s.file, b));
    const tl = s.tooltipLabel || {};
    for (const k of Object.keys(tl)) items.push(() => compileExpression(dummy, s.file, tl[k]));
    for (const item of items) {
      try { item(); } catch (e) {
        if (e instanceof SyntaxError) return `${location(e).replace("[", ":").replace(":-1]", "")}: SyntaxError: ${e.message}`;
        throw e;
      }
    }
    for (const e of Object.values(s.ids || {})) {
      if (e.kind === "component") {
        const err = syntaxCheck(e.spec);
        if (err) return err;
      }
    }
  }
  return null;
}

function render(format, text) {
  let rich;
  if (format === "RichText" || format === "StyledText") rich = true;
  else if (format === "AutoText") rich = /^\s*<[A-Za-z!]/.test(text) && /<\/?[A-Za-z][^>]*>/.test(text);
  else rich = false;
  if (!rich) return { rich: false, lines: String(text).split("\n") };
  let t = String(text)
    .replace(/\s+/g, " ")
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<\/(p|div|tr|li|h\d)>/gi, "\n")
    .replace(/<[^>]+>/g, "");
  t = t.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&nbsp;/g, " ").replace(/&amp;/g, "&");
  return { rich: true, lines: t.split("\n").map((s) => s.trim()).filter(Boolean) };
}

function main() {
  const barErr = syntaxCheck(input.bar);
  if (barErr) {
    process.stdout.write(JSON.stringify({ syntaxError: barErr }));
    return;
  }
  const out = { log: warnings, apis: {}, tooltip: null, rootProps: [] };
  const bar = makeInstance(input.bar, {});
  out.rootProps = Reflect.ownKeys(bar);

  // ShellRoot.configureBar()
  const shellStub = {
    pluginShellForBarEntry(key) { return { pluginId: key }; },
    pluginShellForId(id) { return { pluginId: id }; },
  };
  const inject = {
    omarchyPath: "/usr/share/omarchy",
    shell: shellStub,
    manifest: { id: input.barConfig.id || "omarchy.bar" },
    barWidgetRegistry: { widgets: {}, revision: 0, metadataFor() { return null; } },
    pluginRegistry: null,
    barConfig: JSON.parse(JSON.stringify(input.barConfig || {})),
  };
  for (const [k, v] of Object.entries(inject)) {
    if (k in bar) {
      try { bar[k] = v; } catch (e) { warn(e); }
      META.get(bar).reevaluate();
    }
  }

  // Module slots for installed bar widgets ask the bar for their API.
  const returned = {};
  for (const w of input.widgets) {
    let api = null;
    let error = null;
    try {
      api = typeof bar.pluginBarApiFor === "function" ? bar.pluginBarApiFor(w.id, w.id, false) : null;
    } catch (e) {
      warn(e);
      error = String(e.message);
    }
    returned[w.id] = api || null;
    const meta = api ? META.get(api) : null;
    let expectedLayout = null;
    try { expectedLayout = JSON.stringify(bar.publicLayoutConfig()); } catch (e) { expectedLayout = null; }
    let synced = false;
    if (meta) {
      let actual = null;
      try { actual = JSON.stringify(api.layoutConfig); } catch (e) { actual = null; }
      synced = meta.assigned.includes("layoutConfig") && meta.assigned.includes("clickTargets")
        && meta.assigned.includes("activePopout") && actual !== null && actual === expectedLayout;
    }
    out.apis[w.id] = {
      returnedToWidget: !!api,
      error,
      bound: meta ? [...new Set(meta.bound)].sort() : [],
      assigned: meta ? [...new Set(meta.assigned)].sort() : [],
      synced,
      values: meta ? Object.fromEntries(["position", "vertical", "barSize", "transparent"].map((k) => [k, api[k]])) : {},
      layoutWidgetIds: synced ? ["left", "center", "right"].flatMap((s) => (api.layoutConfig[s] || []).map((e) => (e && e.id) || e)) : [],
    };
  }

  // Hover the TopStats icon.
  const hovered = input.widgets.find((w) => w.id === input.hover);
  if (hovered && hovered.spec) {
    let widget = null;
    try {
      widget = makeInstance(hovered.spec, { bar: returned[hovered.id], settings: hovered.settings });
    } catch (e) { warn(e); }
    if (widget && typeof widget.showHoverTooltip === "function") {
      try { widget.showHoverTooltip(); } catch (e) { warn(e); }
    }
    const tl = input.bar.tooltipLabel || {};
    const level = META.get(bar).levels[META.get(bar).levels.length - 1];
    let format = "AutoText";
    let text = "";
    try { if (tl.textFormat) format = compileExpression(level.scope, input.bar.file, tl.textFormat)(); } catch (e) { warn(e); }
    try { text = tl.text ? String(compileExpression(level.scope, input.bar.file, tl.text)()) : ""; } catch (e) { warn(e); }
    const shown = !!bar.tooltipShown && text !== "";
    const r = shown ? render(format, text) : { rich: false, lines: [] };
    out.tooltip = { widget: hovered.id, shown, textFormat: format, renderedAsRichText: r.rich, lines: r.lines, rawText: text };
  }

  // A plain multi-line tooltip from another widget (the stock convention).
  const plain = input.widgets.find((w) => w.id !== input.hover && returned[w.id]);
  if (plain) {
    const api = returned[plain.id];
    const target = { owner: plain.id };
    try { api.hideTooltip(null); } catch (e) { /* ignore */ }
    try { if (typeof bar.hideTooltip === "function") bar.hideTooltip(null); } catch (e) { warn(e); }
    try { api.showTooltip(target, input.plainTooltip); } catch (e) { warn(e); }
    const tl = input.bar.tooltipLabel || {};
    const level = META.get(bar).levels[META.get(bar).levels.length - 1];
    let format = "AutoText";
    let text = "";
    try { if (tl.textFormat) format = compileExpression(level.scope, input.bar.file, tl.textFormat)(); } catch (e) { warn(e); }
    try { text = tl.text ? String(compileExpression(level.scope, input.bar.file, tl.text)()) : ""; } catch (e) { warn(e); }
    const shown = !!bar.tooltipShown && text !== "";
    const r = shown ? render(format, text) : { rich: false, lines: [] };
    out.plainTooltip = { widget: plain.id, shown, textFormat: format, renderedAsRichText: r.rich, lines: r.lines };
  }
  process.stdout.write(JSON.stringify(out));
}

main();
