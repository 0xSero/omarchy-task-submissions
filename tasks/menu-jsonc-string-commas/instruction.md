A custom Omarchy launcher menu reloads with headings or commands that no
longer match the JSONC file. The menu still opens, so the mismatch is easy
to miss until a heading or command looks wrong. Some entries include commas.

Fix `/app/MenuModel.js` so a reload shows the menu as written.

Keep the rest of the menu parser working:
- Full-line `//` comments are ignored, including comments that contain
  commas or quotes. `//` inside a string is part of the value.
- Real trailing commas in objects and arrays are accepted.
- Nested menu ids such as `tools.mkdir` still parse, with parent `tools`.
- `keepMenuRows` keeps the previous rows when a file is not valid JSON.
  A file that contains only comments is an empty menu.
