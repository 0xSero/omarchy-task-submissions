// Runs BarWidget.qml without Quickshell. Loads the QML file, its Curve.js
// import, timers, processes and handlers on a virtual clock, with a synthetic
// battery. Shell commands are really executed, so whatever the widget logs
// ends up in a real CSV under $HOME. Nothing here depends on how the widget
// coordinates its instances.
//
// usage: node bar.cjs <plugin dir> <sysfs dir> <bin dir> < scenario.json
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { spawnSync } = require('child_process');

const [pluginDir, sysDir, binDir] = process.argv.slice(2);
const SYSFS = '/sys/class/power_supply';
const R_PACK = 0.30;
const LATENCY = 40;
const errors = [];
const warn = (where, e) => { if (errors.length < 20) errors.push(`${where}: ${e && e.message || e}`); };

// ---------------------------------------------------------------- QML parser
const IDENT = /[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*/y;
const compiles = code => { try { new vm.Script(code); return true; } catch { return false; } };
const isExpr = text => compiles(`(function(){ return (${text}\n) })`);
const isBody = text => compiles(`(function(){ ${text}\n })`);

class Parser {
  constructor(src) { this.s = src; this.i = 0; }
  fail(msg) { throw new Error(`QML line ${this.s.slice(0, this.i).split('\n').length}: ${msg}`); }
  ws() {
    for (;;) {
      const s = this.s;
      if (/[\s;]/.test(s[this.i] || '')) this.i++;
      else if (s.startsWith('//', this.i)) { const n = s.indexOf('\n', this.i); this.i = n < 0 ? s.length : n; }
      else if (s.startsWith('/*', this.i)) this.i = s.indexOf('*/', this.i) + 2;
      else return;
    }
  }
  peekIdent() { IDENT.lastIndex = this.i; const m = IDENT.exec(this.s); return m ? m[0] : ''; }
  ident() { this.ws(); const id = this.peekIdent(); if (!id) this.fail('expected a name'); this.i += id.length; return id; }
  // Advance over one string, comment or character.
  step() {
    const s = this.s, c = s[this.i];
    if (c === '"' || c === "'" || c === '`') {
      this.i++;
      while (this.i < s.length && s[this.i] !== c) {
        if (s[this.i] === '\\') this.i++;
        else if (c === '`' && s.startsWith('${', this.i)) { this.i++; this.balanced(); continue; }
        this.i++;
      }
      this.i++;
    } else if (s.startsWith('//', this.i)) { const n = s.indexOf('\n', this.i); this.i = n < 0 ? s.length : n; }
    else if (s.startsWith('/*', this.i)) this.i = s.indexOf('*/', this.i) + 2;
    else if (c === '/') {
      const before = s.slice(0, this.i).trimEnd().slice(-1);
      const regex = '(,=:[!&|?{};'.includes(before) && /\/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n[])+\/[a-z]*/y;
      if (regex) { regex.lastIndex = this.i; const m = regex.exec(s); if (m) { this.i += m[0].length; return; } }
      this.i++;
    } else this.i++;
  }
  balanced() {
    const start = this.i;
    let depth = 0;
    do {
      if (this.i >= this.s.length) this.fail('unbalanced brackets');
      const c = this.s[this.i];
      if ('({['.includes(c)) depth++;
      else if (')}]'.includes(c)) depth--;
      this.step();
    } while (depth > 0);
    return this.s.slice(start, this.i);
  }
  looksLikeObject() {
    const m = /([A-Z][\w$]*|[A-Za-z_][\w$]*(?:\.[\w$]+)*\.[A-Z][\w$]*)\s*\{/y;
    m.lastIndex = this.i;
    return m.test(this.s);
  }
  object() {
    const node = { type: this.ident(), id: null, props: new Map(), funcs: [], aliases: [], children: [], declared: new Set() };
    this.ws();
    if (this.peekIdent() === 'on') { this.ident(); node.on = this.ident(); this.ws(); }
    if (this.s[this.i] !== '{') this.fail(`expected { after ${node.type}`);
    this.i++;
    for (;;) {
      this.ws();
      if (this.i >= this.s.length) this.fail('unexpected end of file');
      if (this.s[this.i] === '}') { this.i++; return node; }
      if (this.looksLikeObject()) { node.children.push(this.object()); continue; }
      this.member(node);
    }
  }
  member(node) {
    let name = this.ident();
    if (name === 'function' || name === 'async') {
      if (name === 'async') this.ident();
      const fn = this.ident();
      this.ws();
      const params = this.balanced().slice(1, -1).replace(/:\s*[\w.<>]+/g, '');
      this.ws();
      if (this.s[this.i] === ':') { this.i++; this.ident(); this.ws(); }
      node.funcs.push({ name: fn, params, body: this.balanced() });
      return;
    }
    if (name === 'signal') { const sig = this.ident(); node.funcs.push({ name: sig, params: '', body: '{}' }); this.ws(); if (this.s[this.i] === '(') this.balanced(); return; }
    if (name === 'enum') { this.ident(); this.ws(); this.balanced(); return; }
    if (name === 'component') { this.ident(); this.ws(); if (this.s[this.i] === ':') this.i++; this.ws(); this.object(); return; }
    let declared = false;
    while (['readonly', 'required', 'default', 'final'].includes(name)) name = this.ident();
    if (name === 'property') {
      declared = true;
      const type = this.ident();
      if (this.s[this.i] === '<') this.i = this.s.indexOf('>', this.i) + 1;
      name = this.ident();
      node.declared.add(name);
      if (type === 'alias') { this.ws(); this.i++; this.ws(); node.aliases.push([name, this.ident()]); return; }
      while (' \t'.includes(this.s[this.i])) this.i++;
      if (this.s[this.i] !== ':') {
        const zero = { int: '0', real: '0', double: '0', bool: 'false', string: '""' }[type] || 'undefined';
        node.props.set(name, { expr: zero });
        return;
      }
    }
    this.ws();
    if (this.s[this.i] === '{' && !declared) {            // grouped: font { bold: true }
      this.i++;
      const group = { props: new Map(), funcs: [], aliases: [], children: [], declared: new Set() };
      for (this.ws(); this.s[this.i] !== '}'; this.ws()) this.member(group);
      this.i++;
      for (const [k, v] of group.props) node.props.set(`${name}.${k}`, v);
      return;
    }
    if (this.s[this.i] !== ':') this.fail(`expected : after ${name}`);
    this.i++;
    this.ws();
    if (name === 'id') { node.id = this.ident(); return; }
    node.props.set(name, this.value());
  }
  value() {
    if (this.looksLikeObject()) return { object: this.object() };
    if (this.s[this.i] === '[') {
      const save = this.i++;
      this.ws();
      if (this.looksLikeObject()) {
        const list = [];
        for (; this.s[this.i] !== ']'; this.ws()) { if (this.s[this.i] === ',') this.i++; else list.push(this.object()); }
        this.i++;
        return { list };
      }
      this.i = save;
    }
    if (this.s[this.i] === '{') return { body: this.balanced() };
    const start = this.i;
    let text = '';
    for (;;) {
      const c = this.s[this.i];
      const end = c === undefined || c === ';' || c === '}' || c === '\n';
      if (end) {
        text = this.s.slice(start, this.i);
        const next = this.s.slice(this.i).replace(/^(?:\s+|\/\/[^\n]*|\/\*[^]*?\*\/)+/, '');
        const goesOn = c === '\n' && /^(?:[?.*%&|=<>+,)\]]|:|-|\/(?![/*])|in\b|instanceof\b|else\b)/.test(next);
        if (!goesOn && isExpr(text)) return { expr: text };
        if (!goesOn && isBody(text)) return { body: text };
        if (c !== '\n') this.fail(`cannot read value: ${text}`);
        this.i++;
      } else if ('({['.includes(c)) this.balanced();
      else this.step();
    }
  }
  file() {
    const imports = [];
    for (;;) {
      this.ws();
      const m = /(?:pragma[^\n]*|import\s+([^\n;]+))/y;
      m.lastIndex = this.i;
      const hit = m.exec(this.s);
      if (!hit) break;
      if (hit[1]) {
        const js = /^["']([^"']+\.m?js)["']\s+as\s+(\w+)/.exec(hit[1]);
        const mod = /^([\w.]+)(?:\s+[\d.]+)?(?:\s+as\s+(\w+))?/.exec(hit[1]);
        if (js) imports.push({ js: js[1], as: js[2] });
        else if (mod) imports.push({ module: mod[1], as: mod[2] });
      }
      this.i += hit[0].length;
    }
    return { imports, root: this.object() };
  }
}

// ------------------------------------------------------------- virtual clock
let nowMs = 0;
let seq = 0;
let queue = [];
const after = (ms, owner, run) => { const ev = { at: nowMs + ms, seq: seq++, owner, run }; queue.push(ev); return ev; };
const cancel = ev => { queue = queue.filter(e => e !== ev); };
function runUntil(end) {
  for (;;) {
    let next = null;
    for (const e of queue) if (e.at <= end && (!next || e.at < next.at || (e.at === next.at && e.seq < next.seq))) next = e;
    if (!next) break;
    cancel(next);
    nowMs = Math.max(nowMs, next.at);
    next.run();
  }
  nowMs = end;
}
const VirtualDate = new Proxy(Date, {
  construct: (target, args) => args.length ? new target(...args) : new target(nowMs),
  apply: () => new Date(nowMs).toString(),
  get: (target, key) => key === 'now' ? () => nowMs : target[key],
});

// ----------------------------------------------------------- fake power supply
const power = { ac: true, status: 'Full', ocv: 12.6, watts: 0, broken: false };
let ramp = null;
function writeSysfs() {
  if (ramp) power.ocv = ramp.from + (ramp.to - ramp.from) * Math.min(1, (nowMs - ramp.start) / ramp.ms);
  const sign = power.ac ? -1 : 1;
  const d = power.ocv * power.ocv - sign * 4 * power.watts * R_PACK;
  const volts = power.watts ? (power.ocv + Math.sqrt(d)) / 2 : power.ocv;
  const amps = power.watts / volts;
  const files = {
    'AC0/online': power.ac ? 1 : 0, 'AC0/type': 'Mains', 'BAT0/type': 'Battery', 'BAT0/present': 1,
    'BAT0/status': power.status, 'BAT0/capacity': 55,
    'BAT0/voltage_now': power.broken ? 0 : Math.round(volts * 1e6),
    'BAT0/current_now': Math.round(amps * 1e6),
    'BAT0/charge_now': 1500000, 'BAT0/charge_full': 3000000,
  };
  for (const [name, value] of Object.entries(files)) {
    const file = path.join(sysDir, name);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, `${value}\n`);
  }
}
const redirect = text => String(text).split(SYSFS).join(sysDir);
function execute(command, extraEnv) {
  writeSysfs();
  const argv = Array.from(command || [], redirect);
  if (!argv.length) return { status: 1, stdout: '', stderr: 'empty command' };
  const out = spawnSync(argv[0], argv.slice(1), {
    encoding: 'utf8', timeout: 10000,
    env: { ...process.env, ...extraEnv, PATH: `${binDir}:${process.env.PATH}`, VIRTUAL_NOW: String(Math.floor(nowMs / 1000)) },
  });
  if (out.error) warn(argv[0], out.error);
  else if (out.status) warn(argv[0], out.stderr || `exit ${out.status}`);
  return out;
}

// --------------------------------------------------------------- JS contexts
function addGlobals(ctx) {
  Object.assign(ctx, {
    Date: VirtualDate,
    console: { log() {}, info() {}, debug() {}, warn() {}, error() {} },
    Qt: {
      LeftButton: 1, RightButton: 2, MiddleButton: 4,
      resolvedUrl: p => `file://${path.join(pluginDir, String(p))}`,
      callLater: (fn, ...args) => after(0, null, () => { try { fn(...args); } catch (e) { warn('callLater', e); } }),
      rgba: () => '', quit() {},
    },
    qsTr: s => s,
  });
  vm.runInContext(`String.prototype.arg = function (v) {
    var low = null; this.replace(/%(\\d+)/g, function (_, n) { n = +n; if (low === null || n < low) low = n; });
    return low === null ? String(this) : this.replace(new RegExp('%' + low + '(?!\\\\d)', 'g'), function () { return String(v); });
  };`, ctx);
  return ctx;
}
function loadScript(file) {
  const source = fs.readFileSync(path.join(pluginDir, file), 'utf8');
  const shared = /^\s*(?:\/\/[^\n]*\n|\/\*[^]*?\*\/|\s)*\.pragma\s+library/.test(source);
  const ctx = addGlobals(vm.createContext({}));
  vm.runInContext(source.replace(/^\s*\.(?:pragma|import)[^\n]*/gm, ''), ctx, { filename: file });
  const name = key => typeof key === 'string' && /^[A-Za-z_$][\w$]*$/.test(key);
  const api = new Proxy({}, {
    get: (_, key) => name(key) ? vm.runInContext(`typeof ${key} === 'undefined' ? undefined : ${key}`, ctx) : undefined,
    set: (_, key, value) => { ctx.__value = value; vm.runInContext(`${key} = __value`, ctx); return true; },
    has: (_, key) => name(key) && vm.runInContext(`typeof ${key} !== 'undefined'`, ctx),
  });
  return { shared, api };
}

const translations = () => {
  const table = JSON.parse(fs.readFileSync(path.join(pluginDir, 'i18n/en.json'), 'utf8'));
  return (key, ...args) => args.reduce((s, a, i) => s.replace(`%${i + 1}`, a), String(table[key] ?? key));
};
const blank = new Proxy(function () {}, {
  get: (_, key) => key === Symbol.toPrimitive ? () => '' : blank, apply: () => blank, set: () => true,
});
const I18n = { formatNumber: (v, digits) => Number(v).toFixed(digits || 0) };
const Style = new Proxy({ space: n => n }, { get: (t, k) => k in t ? t[k] : blank });
const Commons = { I18n, Style, Color: blank };
const Quickshell = {
  execDetached: command => { execute(Array.isArray(command) ? command : command.command, command.environment); },
  env: name => name === 'HOME' ? process.env.HOME : process.env[name],
  screens: [],
};

// --------------------------------------------------------------- QML runtime
const SIGNAL_ARGS = { onRead: 'data', onExited: 'exitCode, exitStatus', onPressed: 'mouseButton', onClicked: 'mouse' };
const LAZY = new Set(['Component', 'Repeater', 'Instantiator', 'Variants', 'Loader', 'LazyLoader']);
const INHERITED = new Set(['bar', 'moduleName', 'settings', 'screen', 'implicitWidth', 'implicitHeight', 'width', 'height',
  'x', 'y', 'z', 'visible', 'enabled', 'opacity', 'parent', 'state', 'data', 'children', 'objectName', 'clip', 'focus']);

class Shell {                                    // one QML engine lifetime
  constructor() { this.libs = new Map(); this.bars = new Map(); }
  script(file) {
    if (this.libs.has(file)) return this.libs.get(file);
    const lib = loadScript(file);
    if (lib.shared) this.libs.set(file, lib.api);
    return lib.api;
  }
}

class Bar {
  constructor(shell, name) {
    this.name = name;
    this.alive = true;
    this.objects = [];
    this.ids = {};
    this.ctx = addGlobals(vm.createContext({}));
    this.names = { Commons, I18n, Style, Color: blank, Quickshell, Process: { exec: Quickshell.execDetached } };
    const doc = new Parser(fs.readFileSync(path.join(pluginDir, 'BarWidget.qml'), 'utf8')).file();
    for (const im of doc.imports) {
      if (im.js) this.names[im.as] = shell.script(im.js);
      else if (im.as) this.names[im.as] = im.module === 'qs.Commons' ? Commons : { Quickshell, ...Commons };
    }
    this.root = this.build(doc.root, null);
    this.settle();
    for (const o of this.objects) o.seen = this.snapshot(o);
    this.completed = true;
    for (const o of [...this.objects].reverse()) this.fire(o, 'Component.onCompleted');
    for (const o of this.objects) this.sync(o);
    this.settle();
  }

  build(node, parent) {
    const o = { node, type: node.type.split('.').pop(), parent, values: {}, cache: {}, kids: [], bar: this };
    this.objects.push(o);
    o.methods = this.builtins(o);
    o.self = new Proxy({}, {
      has: (_, key) => this.owns(o, key),
      get: (_, key) => typeof key === 'symbol' ? undefined : this.read(o, key),
      set: (_, key, value) => { this.write(o, key, value); return true; },
    });
    o.scope = new Proxy({}, {
      has: (_, key) => typeof key === 'string' && (key in this.ids || this.owns(o, key) || this.owns(this.root || o, key) || key in this.names),
      get: (_, key) => {
        if (typeof key === 'symbol') return undefined;
        if (key in this.ids) return this.ids[key].self;
        if (this.owns(o, key)) return this.read(o, key);
        if (this.owns(this.root, key)) return this.read(this.root, key);
        return this.names[key];
      },
      set: (_, key, value) => { this.write(this.owns(o, key) ? o : this.root, key, value); return true; },
    });
    if (!parent) this.root = o;
    if (node.id) this.ids[node.id] = o;
    for (const fn of node.funcs) o.methods[fn.name] = this.compile(o, fn.params, fn.body);
    for (const [key, value] of node.props) {
      if (value.object) o.values[key] = this.build(value.object, o).self;
      if (value.list) o.values[key] = value.list.map(n => this.build(n, o).self);
      if (value.object) o.cache[key] = this.objects.find(x => x.self === o.values[key]);
    }
    if (!LAZY.has(o.type)) for (const child of node.children) o.kids.push(this.build(child, o));
    return o;
  }

  compile(o, params, body) {
    const make = vm.runInContext(`(function (__scope) { with (__scope) { return function (${params}) { 'use strict';\n${body}\n}; } })`, this.ctx);
    return make(o.scope).bind(o.self);
  }

  builtins(o) {
    const methods = {};
    if (o.type === 'Timer') Object.assign(methods, {
      start: () => this.write(o, 'running', true),
      stop: () => this.write(o, 'running', false),
      restart: () => { this.write(o, 'running', false); this.write(o, 'running', true); },
    });
    if (o.type === 'Process') Object.assign(methods, {
      exec: arg => { this.write(o, 'command', Array.isArray(arg) ? arg : arg.command); this.write(o, 'running', false); this.write(o, 'running', true); },
      startDetached: () => { execute(this.read(o, 'command'), this.read(o, 'environment')); },
      write() {}, signal() {},
    });
    if (o.type === 'Translations') methods.t = translations();
    if (o.type === 'FileView') {
      const file = () => redirect(this.read(o, 'path') || '').replace(/^file:\/\//, '');
      const text = () => { writeSysfs(); try { return fs.readFileSync(file(), 'utf8'); } catch { return ''; } };
      Object.assign(methods, {
        text, data: text, waitForJob: () => true, writeAdapter() {},
        reload: () => after(1, this, () => this.fire(o, fs.existsSync(file()) ? 'onLoaded' : 'onLoadFailed')),
        setText: value => { fs.mkdirSync(path.dirname(file()), { recursive: true }); fs.writeFileSync(file(), String(value)); after(1, this, () => this.fire(o, 'onSaved')); },
      });
    }
    for (const m of ['fittedContentWidth', 'fittedContentHeight']) if (o.type === 'PopupCard') methods[m] = n => n;
    return methods;
  }

  owns(o, key) {
    return !!o && typeof key === 'string' && (key in o.values || o.node.props.has(key) || key in o.methods ||
      o.node.declared.has(key) || o.node.aliases.some(a => a[0] === key) ||
      (o === this.root && INHERITED.has(key)) || (['Timer', 'Process'].includes(o.type) && key === 'running') || key === 'parent');
  }
  read(o, key) {
    if (key in o.values) return o.values[key];
    if (key in o.methods) return o.methods[key];
    const alias = o.node.aliases.find(a => a[0] === key);
    if (alias) return alias[1].split('.').reduce((v, k, i) => i ? v[k] : this.ids[k].self, null);
    const value = o.node.props.get(key);
    if (value && (value.expr !== undefined || value.body !== undefined)) {
      o.getters ??= {};
      o.getters[key] ??= this.compile(o, '', value.expr !== undefined ? `return (${value.expr}\n)` : value.body);
      return o.getters[key]();
    }
    if (key === 'running') return false;
    if (key === 'parent') return o.parent ? o.parent.self : undefined;
    const prefix = `${key}.`;
    if ([...o.node.props.keys()].some(k => k.startsWith(prefix)))
      return new Proxy({}, { get: (_, sub) => typeof sub === 'string' ? this.read(o, prefix + sub) : undefined,
                             set: (_, sub, v) => { this.write(o, prefix + sub, v); return true; } });
    return undefined;
  }
  write(o, key, value) {
    if (o === this.root && !this.owns(o, key)) throw new TypeError(`Cannot assign to non-existent property "${key}"`);
    const alias = o.node.aliases.find(a => a[0] === key);
    if (alias) {
      const parts = alias[1].split('.');
      const last = parts.pop();
      parts.reduce((v, k, i) => i ? v[k] : this.ids[k].self, null)[last] = value;
    } else o.values[key] = value;
    if (!this.completed) return;
    this.sync(o);
    this.settle();
  }

  // Fire on<Property>Changed handlers until nothing moves.
  watched(o) {
    const list = [...o.node.props.keys()].filter(k => /^on[A-Z_]\w*Changed$/.test(k)).map(k => ({ key: k, target: o, run: a => this.fire(o, k, ...a) }));
    if (o.type === 'Connections') {
      const target = this.objects.find(x => x.self === this.read(o, 'target')) || o.parent;
      for (const f of o.node.funcs) if (/^on[A-Z]\w*Changed$/.test(f.name)) list.push({ key: f.name, target, run: () => o.methods[f.name]() });
    }
    return list.map(w => ({ ...w, prop: w.key[2].toLowerCase() + w.key.slice(3, -7) }));
  }
  snapshot(o) {
    const seen = {};
    for (const w of this.watched(o)) { try { seen[w.key] = this.read(w.target, w.prop); } catch (e) { warn(w.key, e); } }
    return seen;
  }
  settle() {
    if (!this.completed || !this.alive) return;
    for (let round = 0, moved = true; moved && round < 50; round++) {
      moved = false;
      for (const o of this.objects) {
        for (const w of this.watched(o)) {
          let value;
          try { value = this.read(w.target, w.prop); } catch (e) { warn(w.key, e); continue; }
          if (Object.is(value, o.seen[w.key])) continue;
          o.seen[w.key] = value;
          moved = true;
          try { w.run([]); } catch (e) { warn(w.key, e); }
        }
        this.sync(o);
      }
    }
  }

  fire(o, name, ...args) {
    const value = o.node.props.get(name);
    if (!value) return;
    try {
      const code = value.expr ?? value.body;
      const isFn = value.expr !== undefined && /^\s*(?:function\b|\([^()]*\)\s*=>|[\w$]+\s*=>)/.test(code);
      const method = value.expr !== undefined && /^\s*[\w$.]+\s*$/.test(code);
      o.handlers ??= {};
      o.handlers[name] ??= this.compile(o, isFn || method ? '' : SIGNAL_ARGS[name] || '', isFn || method ? `return (${code}\n)` : code);
      if (isFn || method) { const fn = o.handlers[name](); if (typeof fn === 'function') fn(...args); }
      else o.handlers[name](...args);
    } catch (e) { warn(`${o.type}.${name}`, e); }
    this.settle();
  }

  // Bring timers and processes in line with their `running` property.
  sync(o) {
    if (!this.alive || !this.completed || (o.type !== 'Timer' && o.type !== 'Process')) return;
    let running = false;
    try { running = !!this.read(o, 'running'); } catch (e) { warn('running', e); }
    if (running === !!o.active) return;
    o.active = running;
    if (o.event) { cancel(o.event); o.event = null; }
    if (!running) return;
    if (o.type === 'Timer') {
      const tick = () => {
        if (!this.read(o, 'repeat')) { o.event = null; this.write(o, 'running', false); }
        else o.event = after(Math.max(1, Number(this.read(o, 'interval') ?? 1000)), this, tick);
        this.fire(o, 'onTriggered');
      };
      o.event = after(this.read(o, 'triggeredOnStart') ? 0 : Math.max(1, Number(this.read(o, 'interval') ?? 1000)), this, tick);
    } else {
      const out = execute(this.read(o, 'command'), this.read(o, 'environment'));
      o.event = after(LATENCY, this, () => {
        o.event = null;
        this.deliver(o.cache.stdout, out.stdout || '');
        this.deliver(o.cache.stderr, out.stderr || '');
        if (!this.alive) return;
        this.write(o, 'running', false);
        this.fire(o, 'onExited', out.status ?? 1, 0);
      });
    }
  }
  deliver(parser, text) {
    if (!parser) return;
    if (parser.type === 'StdioCollector') {
      this.write(parser, 'text', text);
      this.fire(parser, 'onStreamFinished');
      return;
    }
    const marker = this.read(parser, 'splitMarker') ?? '\n';
    const chunks = marker === '' ? (text ? [text] : []) : text.split(marker);
    if (marker !== '' && chunks[chunks.length - 1] === '') chunks.pop();
    for (const chunk of chunks) this.fire(parser, 'onRead', chunk);
  }
  destroy() {
    for (const o of this.objects) this.fire(o, 'Component.onDestruction');
    this.alive = false;
    queue = queue.filter(e => e.owner !== this);
  }
}

// ------------------------------------------------------------------ scenario
const scenario = JSON.parse(fs.readFileSync(0, 'utf8'));
nowMs = scenario.epoch * 1000;
let shell = new Shell();
const views = [];
for (const step of scenario.steps) {
  const [op, arg] = [step.op, step];
  if (op === 'add') shell.bars.set(arg.bar, new Bar(shell, arg.bar));
  else if (op === 'remove') { shell.bars.get(arg.bar).destroy(); shell.bars.delete(arg.bar); }
  else if (op === 'power') { ramp = null; Object.assign(power, arg); }
  else if (op === 'run') {
    if (arg.to !== undefined) ramp = { from: power.ocv, to: arg.to, start: nowMs, ms: arg.seconds * 1000 };
    runUntil(nowMs + arg.seconds * 1000);
    writeSysfs();
    ramp = null;
  } else if (op === 'suspend') {                 // the clock moves, the widgets do not
    nowMs += arg.seconds * 1000;
    for (const e of queue) e.at += arg.seconds * 1000;
  } else if (op === 'restart') {
    const names = [...shell.bars.keys()];
    for (const bar of shell.bars.values()) bar.destroy();
    queue = [];
    nowMs += arg.seconds * 1000;
    shell = new Shell();
    for (const name of names) shell.bars.set(name, new Bar(shell, name));
  } else if (op === 'view') {
    for (const bar of shell.bars.values()) {
      const button = bar.objects.find(o => o.type === 'WidgetButton');
      const view = { label: arg.label, bar: bar.name };
      try { view.text = String(bar.read(button, 'text')); } catch (e) { warn('text', e); }
      views.push(view);
    }
  } else throw new Error(`unknown step ${op}`);
}
process.stdout.write(JSON.stringify({ views, errors, epoch: nowMs / 1000 }));
