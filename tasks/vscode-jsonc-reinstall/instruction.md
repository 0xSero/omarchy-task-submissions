# Keep my VS Code profile when I reinstall it

I restore my dotfiles before opening Omarchy's Install menu. After installing VS Code again, my font and language overrides disappear. My editor also forgot the argument I picked. A later theme change can undo a repair that looked good right after installation.

Reproduce with `node /app/replay.js`. Fix `/app/editor.js` and `/app/edit.js`. The supplied `/app/jsonc.js` validates JSONC and returns significant tokens with offsets. It is available unchanged to the verifier. Use Node 22 and its standard library. No editor, display, packages or network are needed.

## What these commands should do

- `node /app/editor.js install HOME [THEME]` creates missing files. In `.config/Code/User/settings.json` set the top-level `update.mode` to `"none"`. In `.vscode/argv.json` add `password-store` with value `"gnome-libsecret"` **only if absent**. Keep any explicit value. With a theme, also set `workbench.colorTheme` in the settings. Without one, leave that preference alone.
- `node /app/editor.js theme HOME THEME` sets only `workbench.colorTheme`, creating settings if necessary. Leave the arguments file alone even if it is broken.
- A theme name is a single literal argument. A key with dots is a single key. Nested entries such as language overrides are independent.

## Editing rules

Both files are UTF-8 JSONC objects. Inputs may have a BOM, line or block comments, and trailing commas. Match decoded keys. If a key repeats, the last occurrence wins. Update only its value. Preserve earlier occurrences. A changed value can be replaced as a unit, including comments inside that value.

Keep existing members in their original order. Within each member preserve the bytes from the opening key quote through the end of the value, except for a value you changed. Keep all remaining comments in order and on their original side of existing members. New members can go anywhere at the top level. Separator spacing, indentation and a trailing comma are up to you. Preserve any BOM and the existing line ending convention.

`HOME` is a synthetic directory containing `.omarchy-lab` with the text `fixture` and a newline. Keep the marker check. Only use this explicit home. It can contain spaces. Parent directories are ordinary directories. A file can be a relative symlink to a regular file inside the fixture. Preserve the symlink, update its target, keep existing file modes and leave no extra files. A file whose effective values already meet the request must stay untouched, including its modification time.

Return zero on success. Before writing anything, validate **all** files needed by that command. Fail with nonzero status and leave the fixture untouched on malformed JSONC, a non-object root, a dangling file link or an install where both paths name the same file (including hard links). No concurrent edits or disk failures need to be simulated.
