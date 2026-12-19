An Omarchy bar plugin's data model (`/app/Model.js`) misbehaves: update rows
sort with repos last, GitHub entries are counted as repos, one disk is listed
twice, ages are wrong, and fan data from the `nbfc` daemon shows impossible
numbers. Fix the file. Keep every exported function name and signature.

All functions must be total: never throw, and treat anything that is not
the expected shape as "no data".

## sortRows(rows)

`rows` is a list of `{ source, name }`. Return a new list, input untouched,
ordered by source `repo` < `aur` < `github` (unknown sources last), then by
`name` with `String#localeCompare`. Entries that are not objects are dropped.

## countBySource(rows)

Return `{ repo, aur, github, total }`.

## dedupeDisks(disks)

`disks` is a list of `{ source, mount, usedKb, availKb, pct }`. Two entries
are the same filesystem when their non-empty `source` matches, or, when
either source is empty or `-`, when `usedKb` and `availKb` both match.
Collapse each filesystem to one entry, keeping the one with the SHORTEST
`mount` name, and keep the order in which each filesystem first appeared.
Drop entries without a `mount`.

## formatAge(createdMs, nowMs)

Compact age for a deployment timestamp. Return `""` unless `createdMs` is a
finite number greater than zero. `nowMs` defaults to `Date.now()`. Compute
whole seconds with `Math.floor((nowMs - createdMs) / 1000)`, clamped to at
least 0 (a future timestamp is `0s`). Then:

    < 60 s -> "Ns"    < 60 min -> "Nm"    < 24 h -> "Nh"    else "Nd"

## parseNbfcStatus(text)

Parse the daemon's status JSON. Return `null` when `text` is not a string,
is not JSON, is not an object, or `Fans` is missing, not a list, or yields no
usable fan. Otherwise return `{ readOnly, fans, primary }` where `primary`
is the first fan and each fan is:

    { index, name, tempC, criticalC, auto, critical, current, target,
      requested, steps }

- Keep at most 8 fans. `index` is the fan's position in the kept list.
- Drop a fan only when BOTH its current speed and its temperature are
  unusable numbers.
- `current`, `target`, `requested`: clamp to 0..100 (number or null).
- `tempC`, `criticalC`: clamp to -40..150 (number or null).
- `steps`: clamp to 0..255 (number or null).
- `auto`: true only for JSON `true`. `critical`: true only for JSON `true`.
- `readOnly`: true only for JSON `true`.
- `name`: string, strip control characters, keep only `[A-Za-z0-9 ._+-]`,
  collapse runs of spaces, trim, cut to 40 characters; `Fan` when empty.
- A numeric string such as `"55.6"` is a number; `true`, `null`, `"abc"` and
  missing values are null.

## fanModeLabel(fan)

`Critical` when the fan is in critical mode, else `Auto` when auto, else
`Manual`. `--` when `fan` is null or missing.
