# The monitor audio menu lies after undocking

An Omarchy audio helper builds monitor labels for WirePlumber sinks from ALSA
procfs ELD snapshots. After undocking or card renumbering, `HDMI2` can appear
as `HDMI1`, stale readings overwrite cached names, and after login the label
file looks right while headphones or HDMI profiles stay missing until a
consumer restart succeeds.

Run `/app/fixtures/sample/reproduce.sh` to see the broken helper pick the
wrong card, clobber unrelated labels, and truncate monitor names. Repair
`/app/bin/omarchy-eld-sync`, `/app/lib/eld.py`, and `/app/lib/reconcile.py`
using only Bash and Python's standard library.

## CLI and snapshot contract

    /app/bin/omarchy-eld-sync <state-dir> <snapshot-dir>

* Exit `0` on normal completion and print one line to stdout: `restarted` if
  a restart was attempted and succeeded, or `idle` otherwise. Each call runs
  in a fresh process. `<state-dir>` is an existing private directory.
  `<snapshot-dir>` is read-only.
* `<snapshot-dir>/meta.json` contains `boot` (string), `now` (integer
  monotonic second in this boot), and `wanted` (target card ID string).
* `<snapshot-dir>/cards/` contains one subdirectory per enumerated card slot,
  each with `card.json` (`id`, `number`, `ports` as a list of nonnegative
  integers, `profiles` as a list of strings or `null`, and `jacks` as a JSON
  object mapping decimal port string like `"0"` to boolean; missing means
  unknown) and an optional `eld/` directory holding raw ALSA ELD text files.
* Select the unique card with `id == wanted`. If missing or ambiguous, print
  `idle` and exit `0` without writing anything or restarting. Card numbers
  and slot directory names can change across snapshots.

## Parsing, publication, and recovery rules

* Read only `eld/eld#<N>.0` for each listed port `N` (canonical decimal, e.g.
  `eld#5.0`, not `eld#05.0` or `eld#5.1`), regardless of gaps, order, or
  unrelated files. Each nonblank line is a key and the remainder of the line
  as its value; trim outer whitespace and preserve internal spaces. Keys are
  unique.
* Trust a nonempty `monitor_name` only when `monitor_present` is `1` and
  `eld_valid` is `1`. A confirmed unplug (`jack` is `false`) retains the
  cached label even if stale ELD is present. With invalid, absent, or
  empty-name ELD, remove the label when `jack` is `true` and retain it when
  `jack` is unknown.
* `<state-dir>/labels.json` is the helper's JSON map from node name to label,
  initially absent or valid. Node keys are `"<id>:HDMI<N>"`. Preserve all
  unrelated keys including unlisted ports. Publish only semantic changes by
  replacing `labels.json` atomically (rename into place without unlinking the
  live path first or overwriting in place) before invoking restart. An absent
  file means `{}`. Never create or rewrite `labels.json` when labels are
  unchanged.
* Invoke the executable at `OMARCHY_WP_RESTART` (default
  `/app/bin/omarchy-wp-restart`) with `<card-id>` as its single argument.
  Exit `0` means the consumer restart succeeded; non-zero means failure. The
  callback may inspect `<state-dir>/labels.json` during execution.
* A changed label map needs a restart. Also recover if a non-null `profiles`
  list lacks `"Headphones"` or any listed `"HDMI<N>"` (`null` means the probe
  failed). Missing profiles alone justify at most one attempt per 30 seconds
  per card (including failed attempts). Never throttle new label changes.
  Coalesce both reasons into one call. Failed application of labels stays
  pending until a restart for that card succeeds, retrying only after the
  same 30-second cooldown unless labels change again. Every restart attempt
  starts that card's cooldown. Reboot (`boot` changed) clears pending work
  and cooldowns, but keeps `labels.json`.
* Each restart call is bound to the selected card's consumer: only that
  card's pending work and cooldown are affected, even on success. You may
  keep private state files under `<state-dir>`. No concurrent calls.
