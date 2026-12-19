On my French Bépo keyboard, changing monitor scale steals either workspace 9 or
full screen. Passwords moves with it. After I switch back to US, some old
shortcuts are still missing. My second layout also needs Right Alt for AltGr.

Repair the offline Omarchy model in `/app/lib/keyboard_config.py` and
`/app/lib/keybind_resolver.py`. Only these two files carry over. Keep the existing
function signatures. `lib/model.py` supplies XKB snapshots, default bindings,
a parser for custom chords and the include format. Use the Python standard
library. No live desktop or external commands are needed. Run
`/app/reproduce.py` to see which Bépo shortcuts collide.

## Keyboard selection and Right Alt

- `selected(etc)` returns an ordered list of (layout, variant) string pairs.
  Read `omarchy/keyboard-layouts` under `config_home()` ($XDG_CONFIG_HOME or
  ~/.config). If it contains XKBLAYOUT, use that file alone. Otherwise read
  `etc / 'vconsole.conf'`, defaulting to US (`us`) and an empty variant.
  Only for that plain US console setting may XKB_LAYOUT in
  `etc / 'omarchy/input-method'` select `kr`, `kr:kr104` or `la`. The colon separates the variant.
- Ignore whitespace, # comments and surrounding single or double quotes on
  assignment values. Pair comma-separated XKBLAYOUT and XKBVARIANT by index.
  Preserve empty slots, pad missing variants with empty strings and ignore
  surplus variants.
- `detect_altgr(selected, fcitx_profile_text, xkbcli_runner)` also considers
  whole Fcitx5 profile lines of the form `Name = keyboard-LAYOUT[-VARIANT]`.
  Split at the first hyphen after the layout. Call the supplied runner with
  two strings once per distinct safe pair, in first-seen order, selected
  layouts first. Skip plain US. Require full matches for `[A-Za-z0-9_]+` and
  `[A-Za-z0-9_-]*` respectively. Probe all eligible pairs. Return a boolean
  indicating whether any returned XKB text has the exact token
  `ISO_Level3_Shift` inside a `key <RALT> { ... }` block. Neither
  adjacent character may match `[A-Za-z0-9_]`. For example,
  `key <RALT>{[ISO_Level3_Shift]};` matches, while `MyISO_Level3_Shift` does not.

## One shortcut family

`resolve(primary, keymap, defaults, user_text)` returns a single lowercase
keysym name or `code:N` for all three FAMILY actions. Use only the first
selected pair. Each keymap entry maps a physical code to (unshifted, shifted).
A symbol occurs on at most one physical key. Letters are single Unicode characters
for which `str.isalpha()` is true, including `é`. Use `symbol`, `modifiers` and
`user_chords` in the model for the supported aliases and syntax.

Reserve every key carrying a workspace digit 1–9 on either level. Also
exclude any key occupied by a non-family default or a custom bind with
**any one** of the family's exact modifier sets. Compare physical keys,
including aliases at either level and explicit codes. Ignore modifier order,
modifier case and key-name case. Normalize key names with `model.symbol`.
Super+Ctrl+period (Transcode) can coexist with the family.

1. Prefer `slash` when unshifted and free. If unshifted but occupied, go
   directly to the fallback list.
2. If slash isn't unshifted, try `code:61`. Physical codes must exist, be
   free and have a non-letter base. Never emit `code:61` when
   `moves_letters` is true. For Serbian (`rs`), only variants starting with
   `latin` but not `latinunicode` may use that code.
3. Try FALLBACKS in order. For each free symbol, use its name if unshifted
   or its physical code if shifted and safe under the same rules. Skip
   missing symbols. Bépo should land on `period`.

## Applying a change

`sync(keymaps, defaults, etc)` reads `hypr/bindings.conf` under the config
home if present, resolves the primary pair in the supplied map table and
returns the same key as `resolve`. Regenerate the entire managed
`hypr/omarchy-layout-binds.conf` there, creating the directory if needed.
Follow `render` in the model. Remove only the original three slash bindings
and rebind all three with their original descriptions and commands. For
`slash`, leave an empty include. Repeated runs must give identical bytes.

If no candidate works, both functions must raise ValueError and leave the
previous include intact. Never modify input data or user files.
