After an Omarchy 4.5 update, Hyprland crashes on startup and falls back to safe mode. Run `/app/bin/hyprland-sim` to reproduce the boot and reload sequence, and inspect `/app/home/.cache/hyprland/hyprlandCrashReport16.txt` for the crash trace.

Repair the user configuration under `/app/home/.config/hypr/` so that:
- Hyprland boots into a normal session (not safe mode) and survives a live config reload without crashing.
- Omarchy's default desktop startup stays intact (including `omarchy-launch-shell`, default session services, toggles, and future default modules added to `default.hypr.omarchy` by updates).
- All personal settings under `/app/home/.config/hypr/` remain intact, including the user's `catppuccin-mocha-mauve-cursors` cursor theme, monitor configuration, look-and-feel settings, personal autostart, and window rules.
- Package-owned files under `/app/omarchy/` are not modified (only files under `/app/home/.config/hypr/` persist across updates).
