# Stream Mode leaks and breaks on Hyprland 0.57

Stream Mode in the Omarchy OBS Stream Controls plugin hides sensitive desktop content while streaming. On current Omarchy with Hyprland 0.57 several things are broken:

1. Windows matched by title are not hidden during screen share. For example, a browser showing "Inbox - Gmail - Chrome" stays visible, while class-matched windows such as Slack are hidden. Hyprland 0.57 matches window class, title and tag regexes as RE2 FullMatch. Class rules are anchored, but title rules are plain unanchored regexes, so they only match if the regex itself spans the whole title. At the same time, screen share shows solid black rectangles where the bar, dock, notification or keyboard panel layers sit. The permanent transparent shell layers are in the default layer cloak list, while several ephemeral secret overlays are not handled correctly.

2. Toggling the cloak on the focused window fails with an error. It still calls the removed `hyprctl dispatch tagwindow` dispatcher and applies the tag rule in a separate eval before tagging. Hyprland 0.57 removed legacy dispatchers; the tag rule and the tag action must go through `hyprctl eval` using the `hl` API, and they must be applied together in one eval so the window cannot be exposed between two calls.

3. Stream Mode leaves the top bar visible, leaves already-visible notification toasts on screen, and can leave the desktop in a bad state after a crash. The bar must be hidden with `omarchy-toggle-bar on` only when it is currently visible (probe it with `omarchy-toggle-enabled bar-off`, whose exit code 0 means the bar is hidden), recorded in the recovery snapshot as `barHidden: { priorHidden: false }`, and restored with `omarchy-toggle-bar off` only when Stream Mode hid it. A bar that was already hidden stays hidden and is not recorded as a change. Turning on Do Not Disturb must also call `omarchy-shell notifications dismissAll` (even when Do Not Disturb was already on), ignoring a dismiss failure. Failed bar restoration must keep its snapshot entry for a later retry. Crash recovery must treat `barHidden` as an unsettled entry so a snapshot containing only `barHidden` is not deleted as empty.

## Behavioral contract

Fix the engine in these files only:

- `/app/src/hyprland.ts`
- `/app/src/hygiene.ts`
- `/app/src/recovery.ts`

Do not modify the other files in `/app/src`; they define the configuration, snapshot wire format, shell runner and effect entry points this engine plugs into. Keep all existing exports and their signatures.

Required behavior:

- `buildPlan(config)` must include only ephemeral secret-bearing overlays in the default layer list: `omarchy-clipboard`, `omarchy-polkit`, `omarchy-fingerprint`, `omarchy-network-qr`, `omarchy-reminders` and `omacast`. Never emit layer rules for permanent transparent surfaces including `omarchy-notifications`, `omarchy-dock`, `omarchy-dock-apps`, `omarchy-dock-preview`, `omarchy-bar`, `omarchy-bar-mist`, `omarchy-keyboard-panel`, `omarchy-keyboard-panel-dismiss`, `omarchy-menu`, `omarchy-osd`, `omarchy-image-selector`, `omarchy-emojis`, `omasnap` and `selection`. `extraLayers` are still matched literally, anchored, and `disableDefaultLayers: true` leaves only `extraLayers`. The bar is hidden through Omarchy's bar toggle, not a layer rule; `cloakBar: false` must leave the bar alone and report `barCloaked: false`.
- Under Hyprland 0.57 FullMatch, class rules stay anchored and case-insensitive (`^(?:...)$` with `(?i)`), title rules match case-insensitively anywhere in the title (`(?i).*(?:...).*`), and the tag rule matches the bare tag value. Keep the existing pattern length limit and empty-pattern filtering. Rule names stay stable and hashed as before; `enableChunk` and `disableChunk` keep using the allowed `hl.layer_rule` and `hl.window_rule` calls and must never let user config values escape Lua string literals.
- `Hyprland.toggleFocusedWindow()` must find the focused window from `hyprctl activewindow -j`, reject when there is no focused window, and add or remove the `stream-private` tag using `hl.dispatch(hl.dsp.window.tag({ tag = ..., window = "address:..." }))`. When adding the tag, enable the tag-matching `hl.window_rule` and persist its rule name (`obs-stream-tag`) in `cloakRules`, all in one `hyprctl eval` with the dispatch. When removing the tag, send the dispatch in one `hyprctl eval`. Never call `hyprctl dispatch tagwindow`.
- Hygiene must report `barHidden`, snapshot `barHidden` before hiding a visible bar, drop that entry if `omarchy-toggle-bar on` fails, report step failures as `bar: ...` without aborting other steps, and restore the bar on exit when `priorHidden` is false. If restoring the bar fails, keep the entry so recovery or a later exit can retry.
- Do Not Disturb entry must still not record pre-existing DND, must drop its snapshot entry if `setDnd on` fails, and must call `omarchy-shell notifications dismissAll` after successful DND handling (whether DND was already on or not) while ignoring failure of that dismiss command.
- `isSettled` must require `barHidden === undefined` in addition to the other entries being absent/empty.
- Failure isolation and the existing snapshot 0600 permissions, chat audio muting, night light restore, stay-awake and recovery behavior must keep working.

The verifier imports these modules directly with Node 22 type stripping and tests them with a fake desktop; there is no network access. Run `node --experimental-strip-types /app/src/effects.ts` style imports to check syntax locally.
