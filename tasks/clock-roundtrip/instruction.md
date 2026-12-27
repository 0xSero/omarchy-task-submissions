# Bring back my clock format

I use a custom day and time on my Omarchy bar. A right-click walks through the
presets, but my own pattern never comes back. Sometimes the command line
claims the clock has no format even when I can see it in shell.json.
A few quick clicks can also undo an edit from Settings.

Repair only `/app/clock.cjs` and `/app/bar-get`. This is a headless
reproduction using a synthetic profile on disk. No compositor is required.

```sh
cd /app
cp demo.json /tmp/shell.json
bash bar-get /tmp/shell.json omarchy.clock format
printf 'h\nh\nsave\nsave\n' | node host.cjs /tmp/shell.json
cat /tmp/shell.json
```

**Reading the bar.** Run `bash bar-get PROFILE WIDGET OPTION` on valid JSON.
Search layout sections in bar order (`left`, `centerBegin`, `center`,
`centerEnd`, `right`, `tray`), then in array order. Sections may be absent.
A string names a widget without any stored options. An object has an `id`
and may store options alongside it. Print the first non-null stored value
for the exact widget ID and literal option name. Missing keys do not stop
the search. Print strings raw and other values as compact JSON, then one
newline. False, zero and empty strings count. Exit 0 on success or 1 with
empty stdout if absent. Reading must leave the file alone.

**Right-click.** The host has one clock. It queues one call to
`plan(entry, vertical)` per click (`h` or `v`). Each `save` runs the oldest
callback with the latest clock entry and persists its return value. The bar
may move or change settings between those two events. Apply one step for
the clicked orientation to the settings in effect at save time, even when
several clicks are pending. Preserve all other options and layout entries.

- Horizontal clicks advance `format`, vertical clicks advance
  `verticalFormat`. The corresponding alternates are `formatAlt` and
  `verticalFormatAlt`. Patterns are opaque strings, including whitespace,
  quotes and line breaks. A missing or empty active pattern means the
  first preset.
- Cycle through the matching list in `presets.json`, then the alternate,
  then the user's own custom pattern, wrapping to the start. Omit missing,
  empty and repeated values, keeping their first position.
- Each orientation remembers its most recent custom pattern. A current
  pattern outside the presets and different from the alternate replaces
  that memory. Visiting a preset or the alternate preserves it. A changed
  custom pattern replaces the earlier one.
- The two cycles must survive restarting the host with just the saved JSON.
  You may use the reserved clock field `_cycle` for private JSON state.
  Do not repurpose an alternate or write other files.

In the demo, the first two horizontal saves give `dddd HH:mm`
then `dddd h:mm AP`.
The twelfth horizontal save returns to the original pattern.
