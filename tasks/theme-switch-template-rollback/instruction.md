When `omarchy-theme-set-templates` fails during a theme switch (for example,
because a template cannot be read, a built-in template is broken, or writing
fails), `omarchy-theme-set` ignores the failure and swaps in the half-rendered
theme—clobbering the active theme, leaving transition snapshots behind, and
stranding the shell behind an uncancelled intro cover. Meanwhile, a stale
dangling symlink in `~/.config/omarchy/themed/` shouldn't block switching when a
built-in template exists, and `omarchy-theme-set-glass` mishandles read-only
stylesheets and staged files.

Fix all three files (all three are collected for checking):

- `/app/omarchy/bin/omarchy-theme-set`
- `/app/omarchy/bin/omarchy-theme-set-templates`
- `/app/omarchy/bin/omarchy-theme-set-glass`

Environment notes:

- `/app/omarchy/bin/omarchy-theme-set`, `omarchy-theme-set-templates`,
  `omarchy-theme-set-glass`, and `omarchy-theme-color` are the stock pre-fix
  Omarchy scripts.
- Desktop commands (`hyprctl`, `owe`, `omarchy-shell`,
  `omarchy-theme-bg-boot-intro`, `omarchy-hook`, `omarchy-i18n`,
  `omarchy-notification-send`, `omarchy-restart-*`, and other
  `omarchy-theme-set-*` helpers) are offline stand-ins that log calls to
  `$THEME_TASK_LOG` when set. Set `THEME_TASK_INTRO=1` to simulate a theme with
  a background intro.
- Run tests as user `demo` (non-root) so file permissions (`chmod 000`,
  `chmod 444`) are enforced.

What must change:

- **`/app/omarchy/bin/omarchy-theme-set-templates`**:
  - Detect and propagate errors from temporary table creation/writes,
    `add_template_value`, `add_function_values`, `apply_shell_section_overrides`,
    `render_templates` (including `awk` `getline < file` read failures where
    `status < 0`), and `omarchy-theme-set-glass`, cleaning up temporary files
    and exiting non-zero on failure.
  - Ignore dangling symlinks under `$USER_TEMPLATES_DIR`
    (`~/.config/omarchy/themed/`) with a warning on stderr so a matching
    built-in template can still render, while failing on missing/dangling
    built-in templates under `$OMARCHY_PATH/default/themed/` and failing on
    existing unreadable templates (e.g. `chmod 000`).
- **`/app/omarchy/bin/omarchy-theme-set`**:
  - If `omarchy-theme-set-templates` fails, abort the switch (exit `1`) before
    touching `$CURRENT_THEME_PATH` or `$CURRENT_THEME_NAME_PATH`:
    - If a theme intro cover was prepared (`THEME_BACKGROUND_COVER == "true"`),
      wait for any `$INTRO_PREPARE_PID` and notify the shell via
      `shell_ipc shell cancelThemeIntro "$(stat -Lc '%d:%i' "$NEXT_THEME_PATH" 2>/dev/null)"`.
    - Remove any `$OLD_BACKGROUND_SNAPSHOT` and `$PREPARED_BACKGROUND_SNAPSHOT`
      files created during staging.
- **`/app/omarchy/bin/omarchy-theme-set-glass`**:
  - Distinguish live updates (no theme-dir argument) from staged updates
    (explicit dir argument): on live updates, fail cleanly with non-zero exit
    if an existing target file is read-only (leaving it untouched); on staged
    updates, write via a temporary file in the target's directory and replace
    atomically while preserving permissions.

What must keep working:

- Healthy theme switches render templates into the staged theme, swap it in,
  update `theme.name`, and run the background transition normally.
