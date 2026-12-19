# Dual-GPU ghost internal connector breaks modeless recovery and workspace blocks

On dual-GPU laptops where the iGPU drives the real internal panel (`eDP-1`) and the
unmuxed dGPU still exposes a second internal connector (`eDP-2`) with no display
attached, Hyprland lists the ghost connector as connected and enabled at `0x0`
with no advertised modes and an empty description, make and model:

```json
[
  {
    "name": "eDP-2",
    "width": 0,
    "height": 0,
    "disabled": false,
    "availableModes": [],
    "description": "",
    "make": "",
    "model": ""
  },
  {
    "name": "eDP-1",
    "width": 3072,
    "height": 1920,
    "disabled": false,
    "availableModes": ["3072x1920@60.00Hz"],
    "description": "Apple Computer Inc Color LCD",
    "make": "Apple Computer Inc",
    "model": "Color LCD"
  }
]
```

This causes two user-visible failures:

1. `/app/bin/omarchy-hyprland-monitor-modeless` reports the session as modeless,
   so the Hyprland monitor watcher reloads the compositor forever about every
   60 seconds.
2. `/app/default/hypr/monitor-workspaces.lua` treats the ghost connector as a
   real monitor. It receives an identity and its own phantom workspace block in
   the per-monitor workspace state.

## Required behavior

Fix both files:

- `/app/bin/omarchy-hyprland-monitor-modeless` is a shell helper that queries
  `hyprctl monitors all -j` and uses `jq`. It must keep its existing exit codes:
  `0` when an enabled monitor is modeless, `1` when no enabled monitor is
  modeless, and `2` when the monitor list is unreadable or the compositor query
  fails.

- `/app/default/hypr/monitor-workspaces.lua` is a Lua module loaded by Hyprland.
  Its monitor filtering and workspace assignment live behind `connected()`.

A **ghost internal connector** is an internal connector (`eDP-*`, `LVDS-*` or
`DSI-*`) that is simultaneously:

- `0x0` (`width == 0` and `height == 0`),
- advertising no modes (`availableModes` empty or absent in jq;
  `available_modes` is an explicitly present empty list in Lua),
- carrying no display identity (empty or absent `description`, `make` and
  `model` in the helper; an empty or absent `description` in the Lua module).

Suppress a ghost internal connector only when a real panel is also present:

- In `omarchy-hyprland-monitor-modeless`, suppress it only when another real
  internal panel exists, whether that real panel is enabled or disabled (such as
  a laptop in clamshell mode). External monitors do not make a ghost internal
  connector safe to ignore here.
- In `monitor-workspaces.lua`, exclude it from the connected monitor list only
  when at least one real monitor remains among the non-mirror monitors that are
  not the monitor being removed (`gone`). A mirror or gone monitor does not
  count as real.

Preserve existing behavior:

- A lone `0x0` internal panel with no other real internal panel still triggers
  modeless recovery.
- A `0x0` panel that advertises modes, or still has a description/make/model, is
  a real panel and must still trigger modeless recovery and keep its identity
  and workspace block.
- A disabled real panel in clamshell still counts as real for suppressing the
  ghost.
- Mirrors are still excluded from workspace ownership, and a gone monitor is
  still excluded.
- Healthy single-monitor and multi-monitor setups keep their identities,
  workspace blocks and modeless exit codes unchanged.
