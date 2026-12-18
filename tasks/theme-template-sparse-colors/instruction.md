Switching to a sparse theme (for example, one that only defines `background`
and `foreground`, or sets a key like `accent = ""` or
`hyprland_active_border = ""`) causes `omarchy-theme-set-templates` to emit
`THEME_COLORS: bad array subscript` errors or render empty values instead of
using the template's fallback color in `hypr_gradient`, `shell_gradient`, and
`gradient_start`.

Fix `/app/omarchy/bin/omarchy-theme-set-templates`. Only that file is collected
for checking.

Environment notes:

- `/app/omarchy/bin/omarchy-theme-set-templates` and
  `/app/omarchy/bin/omarchy-theme-color` are the stock Omarchy scripts.
- `omarchy-theme-set-glass` is a no-op stand-in under `/usr/local/bin/`.
- `/home/demo` starts with a sparse `colors.toml` in
  `~/.local/state/omarchy/current/next-theme/colors.toml` and a template in
  `~/.config/omarchy/themed/border.txt.tpl` that reproduces the bug when you
  run `omarchy-theme-set-templates`.

What must change:

- Explicitly empty palette keys (e.g., `accent = ""`,
  `hyprland_active_border = ""`) must be treated as missing by
  `resolve_theme_ref` and `resolve_gradient_color` so gradient helpers fall
  back cleanly to the fallback color or literal value instead of resolving to
  empty strings.
- Missing or empty reference/fallback keys must never trigger Bash
  `bad array subscript` errors on stderr.
- When both the primary reference and the fallback alias are empty/missing in
  `THEME_COLORS`, keep the literal fallback name (just as a missing fallback
  does) rather than returning an empty string or throwing an error.

What must keep working:

- Full themes with populated colors, gradients (single-color, multi-stop with
  angles, `rgb(...)`, `0x...`, `#rrggbb`), `mix` / `mix_strip` / `mix_rgb`
  helpers, and direct `{{ key }}` / `{{ key_strip }}` / `{{ key_rgb }}`
  substitutions must continue to render accurately.
