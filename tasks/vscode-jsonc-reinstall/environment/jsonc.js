"use strict";

// A small read-only lexer for the editor's JSON-with-comments files.
// start/end are JS string offsets (end exclusive), including any initial BOM.
// tokens excludes comments and whitespace but includes trailing commas.
// JSON.parse validates the structure, and reports the effective last values.
function read(text) {
  const tokens = [];
  const lexeme = /[ \t\r\n]+|\/\/[^\r\n]*|\/\*[\s\S]*?\*\/|"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[\da-fA-F]{4}))*"|[{}\[\],:]|null|true|false|-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/y;
  let start = text.charCodeAt(0) === 0xfeff ? 1 : 0;
  while (start < text.length) {
    lexeme.lastIndex = start;
    const match = lexeme.exec(text);
    if (!match) throw new SyntaxError("Invalid JSONC at offset " + start);
    const raw = match[0];
    const end = lexeme.lastIndex;
    if (!/^[ \t\r\n/]/.test(raw)) tokens.push({ start, end, raw });
    start = end;
  }
  const clean = tokens.map(({ raw }, i) => {
    if (raw !== "," || !["}", "]"].includes(tokens[i + 1]?.raw)) return raw;
    // A lone or doubled comma is still invalid.
    if (["{", "[", ",", ":"].includes(tokens[i - 1]?.raw)) throw new SyntaxError("Stray comma");
    return "";
  }).join(" ");
  return { tokens, value: JSON.parse(clean) };
}

module.exports = { read };
