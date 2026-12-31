const assert = require("assert");
const m = require("/app/MenuModel.js");

function rowsById(raw) {
  const rows = m.parseMenuJsonc(raw);
  const out = {};
  for (const row of rows) out[row.id] = row;
  return out;
}

function one(raw) {
  const rows = m.parseMenuJsonc(raw);
  assert.strictEqual(rows.length, 1, JSON.stringify(rows));
  return rows[0];
}

// Commas inside strings before ] or } must survive.
{
  const row = one('{"b": {"label": "x, ]y", "action": "mv f{.bak,}"}}');
  assert.strictEqual(row.label, "x, ]y");
  assert.strictEqual(row.action, "mv f{.bak,}");
}
{
  const row = one('{"b": {"label": "a, }b", "description": "keep, } this"}}');
  assert.strictEqual(row.label, "a, }b");
  assert.strictEqual(row.description, "keep, } this");
}
{
  const row = one('{"b": {"label": "x,]y", "action": "echo a,}b"}}');
  assert.strictEqual(row.label, "x,]y");
  assert.strictEqual(row.action, "echo a,}b");
}

// mkdir brace action fixture
{
  const row = one('{"b": {"label": "Make dirs", "action": "mkdir -p ~/work/{src,docs,}"}}');
  assert.strictEqual(row.action, "mkdir -p ~/work/{src,docs,}");
}

// Escaped quotes before a comma that looks like a trailing comma.
{
  const row = one('{"b": {"label": "say \\"hi\\", ] there"}}');
  assert.strictEqual(row.label, 'say "hi", ] there');
}
// After an escaped quote, a later `, ]` is still inside the string.
// A scanner that toggles on every `"` leaves the string too early and
// eats this comma.
{
  const row = one('{"b": {"label": "say \\"hi, ]\\" there"}}');
  assert.strictEqual(row.label, 'say "hi, ]" there');
}
{
  const row = one('{"b": {"action": "echo \\"x, }\\""}}');
  assert.strictEqual(row.action, 'echo "x, }"');
}

// Backslashes before closing quotes must not keep the scanner inside the string.
{
  const row = one('{"b": {"label": "C:\\\\tmp\\\\", "aliases": ["x",],}}');
  assert.strictEqual(row.label, "C:\\tmp\\");
  assert.deepStrictEqual(row.aliases, ["x"]);
}
{
  const row = one('{"b": {"label": "tail\\\\",}}');
  assert.strictEqual(row.label, "tail\\");
}

// // inside a string is data, including a later comma before ].
{
  const row = one('{"b": {"label": "see // not a comment, ]", "action": "open https://example.test/a,]"}}');
  assert.strictEqual(row.label, "see // not a comment, ]");
  assert.strictEqual(row.action, "open https://example.test/a,]");
}

// Full-line comments with commas and quotes are stripped.
{
  const raw = [
    '// keep this, ] and "quotes,}"',
    '  // indented, } too',
    '{"b": {"label": "ok",}}',
  ].join("\n");
  const row = one(raw);
  assert.strictEqual(row.label, "ok");
}

// Real trailing commas in objects and arrays are removed.
{
  const raw = `{
  "b": {
    "label": "ok",
    "aliases": ["one", "two",],
  },
}`;
  const row = one(raw);
  assert.strictEqual(row.label, "ok");
  assert.deepStrictEqual(row.aliases, ["one", "two"]);
}

// Nested menu ids parse.
{
  const raw = `{
  "tools": { "label": "Tools, ]" },
  "tools.mkdir": {
    "label": "Make dirs",
    "action": "mkdir -p ~/work/{src,docs,}",
  },
}`;
  const rows = rowsById(raw);
  assert.strictEqual(rows.tools.label, "Tools, ]");
  assert.strictEqual(rows.tools.parent, "root");
  assert.strictEqual(rows["tools.mkdir"].parent, "tools");
  assert.strictEqual(rows["tools.mkdir"].action, "mkdir -p ~/work/{src,docs,}");
}

// Healthy JSON without JSONC extras still parses.
{
  const row = one('{"b": {"label": "Plain", "action": "echo hi"}}');
  assert.strictEqual(row.label, "Plain");
  assert.strictEqual(row.action, "echo hi");
}

// keepMenuRows: invalid JSON keeps previous rows; comments-only is an empty menu.
{
  const previous = [{ id: "prev", label: "Keep me" }];
  assert.deepStrictEqual(m.keepMenuRows(previous, "{ broken", false), previous);
  assert.deepStrictEqual(m.keepMenuRows(previous, '{"b":', false), previous);
  assert.deepStrictEqual(m.parseMenuJsonc("// only comments\n  // more, ]\n"), []);
  assert.deepStrictEqual(m.keepMenuRows(previous, "// only comments\n", false), []);
  const kept = m.keepMenuRows(previous, '{"b": {"label": "x, ]y"}}', false);
  assert.strictEqual(kept.length, 1);
  assert.strictEqual(kept[0].label, "x, ]y");
}
