# Keep my CJK fallback when I switch terminal fonts

After I moved my Ghostty settings into dotfiles, the Omarchy font picker says
the new font is active, but a new terminal still uses the old one. On another
machine switching the font makes Japanese characters lose their usual face.
Reproduce both with `python /app/demo.py`. No desktop or installed fonts are
needed.

Fix `/app/font_switch.py` and `/app/font_stack.py`. The picker calls
`python /app/font_switch.py CONFIG [FAMILY]`, with a path to the existing
entry file, from any working directory. Without FAMILY, report the current
regular font stack. With FAMILY, change only its primary face and report the
resulting stack. Success prints one JSON array of strings and exits 0.

## The configuration subset in these homes

* Files are UTF-8 with LF or CRLF endings. A line assigns `key = value` with
  optional spaces or tabs around the key and value. Blank lines and whole-line
  `#` comments are inert.
  Values can be double-quoted or bare. Split at the first equals sign. Inside
  a value, spaces, `#`, `=` and commas are literal. No escapes, embedded quotes,
  or leading/trailing spaces inside values. Names are case-sensitive.
* If CONFIG includes A then B via `config-file`, and A includes C, settings
  take effect in the order CONFIG, A, B, C. Read whole files, one level at
  a time, in encounter order. Resolve paths relative to the file **as named**,
  even if it's a symlink. Process each normalized absolute pathname once,
  counting CONFIG itself. Repeated paths and cycles are skipped. There are
  no hard links or distinct include paths to the same physical file.
* A bare `?path` is optional if missing. A quoted `"?path"` names a required
  file starting with a question mark. Other paths are required. There are
  no empty include directives. A missing optional path can still be required
  by another file. If a required file is missing, exit nonzero
  without editing anything, even if an apparent primary was found earlier.
* Only `font-family` contributes. A blank value or `""` clears the stack.
  Other occurrences append a whole family each, retaining order and duplicates.
  Style-specific settings and all other keys are unrelated.

## What may change on disk

These are versioned dotfiles. Replace only the value inside the effective
primary assignment, keeping its quoting, surrounding whitespace and line
ending. Leave fallbacks, superseded settings, includes and all other bytes
alone. The new name is nonempty and valid in either form. If no primary
survives, append `font-family = "FAMILY"` to the file with the last reset, or
to CONFIG when there was no reset. Use the file's first line ending (LF if
none), separating an unterminated last line and ending the new line.

Follow symlinks when writing without replacing them. Keep file modes and
leave no extra files. A query or a switch to the current primary must not
rewrite any file. Re-read the live files on every invocation.
