'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const { spawn, spawnSync } = require('node:child_process');
const { createInterface } = require('node:readline');
const { once } = require('node:events');
const fs = require('node:fs');
const path = require('node:path');
const { format: H, verticalFormat: V } = require('/app/presets.json');

const id = 'omarchy.clock';
const sections = ['left', 'centerBegin', 'center', 'centerEnd', 'right', 'tray'];

function put(file, value) {
  fs.writeFileSync(file, JSON.stringify(value) + '\n');
}
function read(file) {
  return JSON.parse(fs.readFileSync(file, 'utf8'));
}
function setup(t, clock, section = 'center') {
  const dir = fs.mkdtempSync('/tmp/clock profile ');
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const file = path.join(dir, 'shell.json');
  const layout = { left: ['omarchy.menu'], right: [{ id: 'omarchy.sound', muted: false }] };
  (layout[section] ??= []).push(clock);
  put(file, { version: 1, bar: { layout, position: 'top' }, weather: { format: 'C' } });
  return file;
}

// The CLI must report exactly what is on disk, even if that value is false.
function get(file, widget, key, expected) {
  const before = fs.readFileSync(file, 'utf8');
  const out = spawnSync('bash', ['/app/bar-get', file, widget, key], {
    encoding: 'utf8', timeout: 2000
  });
  const missing = expected === undefined;
  const raw = typeof expected === 'string' ? expected : JSON.stringify(expected);
  assert.equal(out.status, missing ? 1 : 0, 'get ' + key + ' status');
  if (expected && typeof expected === 'object') {
    assert.ok(out.stdout.endsWith('\n') && out.stdout.indexOf('\n') === out.stdout.length - 1);
    assert.deepEqual(JSON.parse(out.stdout), expected);
  } else {
    assert.equal(out.stdout, missing ? '' : raw + '\n', 'get ' + key + ' output');
  }
  assert.equal(fs.readFileSync(file, 'utf8'), before, 'read changed the profile');
}

// Real processes, no sleeps. The acknowledgement is a barrier at which a
// different process may safely edit the profile before the next command.
async function session(file, use) {
  const proc = spawn(process.execPath, ['/app/host.cjs', file], {
    stdio: ['pipe', 'pipe', 'inherit'], timeout: 5000
  });
  const exit = once(proc, 'close');
  const lines = createInterface({ input: proc.stdout })[Symbol.asyncIterator]();
  async function send(command) {
    proc.stdin.write(command + '\n');
    const { value, done } = await lines.next();
    assert.equal(done, false, 'host stopped at ' + command);
    assert.equal(value, command === 'save' ? 'saved' : 'queued');
  }
  try {
    await use(send);
  } finally {
    proc.stdin.end();
    const [status] = await exit;
    assert.equal(status, 0, 'host failed');
  }
}

function visible(doc, section) {
  const slot = doc.bar.layout[section].at(-1);
  if (typeof slot === 'object') delete slot._cycle;
  return doc;
}
function checkSave(file, before, key, expected, section = 'center') {
  const current = before.bar.layout[section];
  const origin = current.pop();
  current.push({ ...(origin === id ? { id } : origin), [key]: expected });
  assert.deepEqual(visible(read(file), section), visible(before, section));
}
async function advance(file, send, axis, expected, section = 'center') {
  const before = read(file);
  await send(axis);
  assert.deepEqual(read(file), before, 'clicked but not saved');
  await send('save');
  checkSave(file, before, axis === 'v' ? 'verticalFormat' : 'format', expected, section);
}
async function walk(file, axis, expected, section) {
  await session(file, async send => {
    for (const next of expected) await advance(file, send, axis, next, section);
  });
}

test('a stored value is visible after shorthand, absent keys and explicit null', t => {
  const file = setup(t, id);
  put(file, { bar: { layout: {
    left: ['omarchy.menu', id, { id }, { id, format: null }],
    center: [{ id, format: 'WW\nHH:mm', flag: false, pair: [2, 'ß'], zero: 0, empty: '' }]
  } } });
  for (const [key, value] of [
    ['format', 'WW\nHH:mm'], ['pair', [2, 'ß']], ['flag', false],
    ['empty', ''], ['zero', 0], ['formatAlt', undefined]
  ]) get(file, id, key, value);
  get(file, 'omarchy.menu', 'format', undefined);
});

test('canonical section order, literal keys and an unconfigured widget', t => {
  const file = setup(t, id);
  for (const [i, section] of sections.entries()) {
    const layout = {};
    for (const side of sections.slice(i).reverse()) {
      layout[side] = [{ id: 'plugin.extra', 'a.b': side }, { id: 'plugin.extra', 'a.b': 'later' }];
    }
    layout[section].unshift({ id: 'omarchy.sound', enabled: true });
    put(file, { bar: { layout } });
    get(file, 'plugin.extra', 'a.b', section);
    get(file, 'omarchy.sound', 'enabled', true);
    get(file, id, 'format', undefined);
  }
});

test('factory cycles stay on their own axis, including shorthand first use', async t => {
  const file = setup(t, id, 'tray');
  await walk(file, 'h', [...H.slice(1), H[0]], 'tray');
  await walk(file, 'v', [...V.slice(1), V[0]], 'tray');
  get(file, id, 'format', H[0]);
  get(file, id, 'verticalFormat', V[0]);
  get(file, id, 'verticalFormatAlt', undefined);
});

test('no alternate supplied: the eleventh save restores a custom primary', async t => {
  const primary = 'ddd HH:mm:ss';
  const file = setup(t, { id, format: primary });
  await walk(file, 'h', H.slice(0, 3));
  // Only shell.json, not process memory or a sidecar, follows the user.
  const other = setup(t, id);
  put(other, read(file));
  await walk(other, 'h', [...H.slice(3), primary, H[0]]);
  get(other, id, 'format', H[0]);
  get(other, id, 'formatAlt', undefined);
});

for (const [axis, key, builtins] of [['h', 'format', H], ['v', 'verticalFormat', V]]) {
  test(axis + ': a distinct alternate and primary survive two restarts', async t => {
    const custom = axis === 'h' ? "'local / 海'  hh:mm:ss" : "dd\n  Ω\n HH:mm ";
    const alt = axis === 'h' ? "'W'ww • ddd" : "mm\n'UTC'\nHH";
    const file = setup(t, {
      id, [key]: custom, [key + 'Alt']: alt, vendor: { layout: ['a', null] }
    });
    await walk(file, axis, [...builtins, alt]);
    await walk(file, axis, [custom, ...builtins]);
    await walk(file, axis, [alt, custom]);
    get(file, id, key, custom);
    get(file, id, key + 'Alt', alt);
  });

  test(axis + ': changing a primary does not accumulate past customs', async t => {
    const file = setup(t, { id, [key]: "'first' HH", [key + 'Alt']: builtins[1] });
    await walk(file, axis, [builtins[0]]);
    for (let n = 1; n <= 4; n++) {
      const next = 'W'.repeat(n) + " '🎐 " + n + "'\nss";
      const doc = read(file);
      doc.bar.layout.center[0][key] = next;
      put(file, doc);
      await walk(file, axis, [...builtins, next, builtins[0]]);
    }
  });

  test(axis + ': empty, duplicate and custom alternates occur at most once', async t => {
    for (const alt of ['', builtins[0], "'Museum' HH:mm"]) {
      const tail = !alt || alt === builtins[0] ? [] : [alt];
      const file = setup(t, { id, [key]: alt, [key + 'Alt']: alt });
      const cycle = [...builtins, ...tail];
      const start = tail.length ? 0 : 1;
      await walk(file, axis, [...cycle, ...cycle].slice(start, start + cycle.length + 1));
    }
  });
}

test('a burst of interleaved clicks commits once each over an intervening edit', async t => {
  const file = setup(t, { id, format: "'old' HH", verticalFormat: V[1], color: 'red' });
  await walk(file, 'h', [H[0]]);
  await session(file, async send => {
    const original = read(file);
    for (const key of ['h', 'v', 'h', 'h']) await send(key);
    assert.deepEqual(read(file), original);
    // Move the live widget and choose a new pattern before the first save.
    const entry = original.bar.layout.center.pop();
    entry.format = "'replacement' HH";
    entry.color = 'green';
    entry.formatAlt = "'weekday' ddd";
    original.bar.layout.right.push(entry);
    original.bar.position = 'left';
    put(file, original);
    for (const [key, next] of [
      ['format', H[0]], ['verticalFormat', V[2]], ['format', H[1]], ['format', H[2]]
    ]) {
      const before = read(file);
      await send('save');
      checkSave(file, before, key, next, 'right');
    }
  });
  await walk(file, 'h', [...H.slice(3), "'weekday' ddd", "'replacement' HH"], 'right');
  get(file, id, 'format', "'replacement' HH");
  get(file, id, 'verticalFormat', V[2]);
});

test('independent custom formats, then a preset edit while a click is pending', async t => {
  const file = setup(t, { id, format: 'hh:mm:ss', verticalFormat: 'mm\nss' });
  await walk(file, 'v', [V[0]]);
  await walk(file, 'h', [H[0]]);
  await session(file, async send => {
    await send('h');
    const doc = read(file);
    doc.bar.layout.center[0].format = H.at(-1);
    put(file, doc);
    await send('save');
    checkSave(file, doc, 'format', 'hh:mm:ss');
  });
  await walk(file, 'v', [...V.slice(1), 'mm\nss']);
});

test('a plain object-only layout stays readable, even when a later entry differs', t => {
  const file = setup(t, id);
  const inactive = { offset: 0, labels: [false, 'AM PM'] };
  put(file, { bar: { layout: { left: [
    { id: id + '.local', enabled: true },
    { id, enabled: false, inactive }, { id, enabled: true }
  ] } } });
  get(file, id, 'enabled', false);
  get(file, id, 'inactive', inactive);
  get(file, id, 'toString', undefined);
});

// Generate a repeatable family of pending writes. Edit only the alternate
// halfway through a burst. Run a second session with just the saved file.
for (const [i, section] of sections.entries()) {
  test(section + ': alternate edit inside a burst, then a fresh session', async t => {
    const [axis, key, stock] = i % 2 ? ['v', 'verticalFormat', V] : ['h', 'format', H];
    const own = " 'site " + i + "'\nHH ";
    const alt = [own, "'late' " + i, stock[0]][Math.floor(i / 2)];
    const extra = alt === own || alt === stock[0] ? [] : [alt];
    const file = setup(t, { id, [key]: own, [key + 'Alt']: "'retired' ddd" }, section);
    const split = 1 + i % (stock.length - 1);
    const burst = [...stock, ...extra, own];
    await session(file, async send => {
      for (let n = 0; n < burst.length; n++) await send(axis);
      for (const [n, expected] of burst.entries()) {
        const doc = read(file);
        if (n === split) {
          const entry = doc.bar.layout[section].at(-1);
          entry[key + 'Alt'] = alt;
          entry.plugin = { tag: 'keep ' + i };
          put(file, doc);
        }
        await send('save');
        checkSave(file, doc, key, expected, section);
      }
    });
    await walk(file, axis, [stock[0]], section);
    get(file, id, key + 'Alt', alt);
  });
}
