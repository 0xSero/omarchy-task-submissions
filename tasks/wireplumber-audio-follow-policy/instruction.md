# The default microphone stops following the default output in Omarchy

On Omarchy, the WirePlumber 0.5 Lua policy in `/app/wireplumber/scripts/audio-follow.lua` is supposed to make the default microphone follow the default output. Users report several failures:

- Selecting a USB-C dock or headset output sometimes leaves a monitor, an analog input, or Bluetooth Pods as the default microphone instead of the dock's `mono-fallback` microphone.
- With AirPods Pro connected, the microphone stays on BlueZ HFP or jumps to an unrelated Pods mic; when Pods is absent it must never pick HFP/SCO.
- On an output with no microphone, a high-priority Pods or HFP stock pick wins instead of a safe built-in mic; when only unsafe mics exist, the default mic is not cleared.
- After switching outputs, picking the same microphone manually again has no effect until WirePlumber is restarted, and a manual pick is lost on unrelated source events.
- A microphone muted at startup is unmuted, and a later manual mute is overwritten on the next event.

Repair the policy in `/app/wireplumber/scripts/audio-follow.lua` and its drop-in `/app/wireplumber/wireplumber.conf.d/51-omarchy-audio-follow.conf`. Keep `/app/wireplumber/scripts/lib/audio-follow-policy.lua` as the declarative settings file; the script must read it with `require("audio-follow-policy")` and merge missing keys with its built-in defaults. Tests may preload `package.loaded["audio-follow-policy"]` before loading the script to test alternate settings.

The tests run the real Lua file under `lua5.4` with a mock WirePlumber 0.5 API (`SimpleEventHook`, `ObjectManager`, `Plugin`, `Json`, `Log`, `Constraint`, `Interest`, `EventInterest`) and drive the registered hooks. Keep the script in the Lua 5.4 common subset and WirePlumber's wplua sandbox: do not use `_G`, `io`, `os.execute`, `loadfile`, `dofile`, or `loadstring`. Internal helper names are free, but the WirePlumber hook behavior and configuration below are required.

## Required behavior

### Hooks and configuration

- Register `SimpleEventHook`s for sink selection (`event.type = select-default-node`, `default-node.type = audio.sink`), source selection (`event.type = select-default-node`, `default-node.type = audio.source`), manual pick tracking (`event.type = metadata-changed`, `metadata.name = default`, `event.subject.key = default.configured.audio.source`), and unmute on switch (`event.type = metadata-changed`, `metadata.name = default`, `event.subject.key = default.audio.source`).
- Both default-node selection hooks must run after all three stock finder hooks (`default-nodes/find-selected-default-node`, `default-nodes/find-stored-default-node`, `default-nodes/find-best-default-node`) and before `default-nodes/apply-default-node`, using `after = { ... }` and `before = { ... }`. When a hook overrides or clears the selection, set `selected-node-priority` to `40000`. Leave the event data untouched when the policy has no override.
- The drop-in config must register `audio-follow.lua` as a `script/lua` component, require both `metadata.default` and `api.mixer`, and make its provided `hooks.default-nodes.*` group `required` in the `main` profile. Do not rely on WirePlumber finding a script under `~/.config`.

### Output following and microphone ranking

- All IDs (`device.id`, `pods.device.id`) may arrive as Lua numbers or strings. Compare them as strings.
- A wired or USB output (non-Bluetooth sink) selects a microphone on the same `device.id` (or matching `device.name` when the sink has no `device.id`). A microphone is a capture node: exclude `media.class = Audio/Sink`, `device.class = monitor`, and node names ending in `.monitor`. Rank same-device candidates by `preferred_source_tokens` in order, matching case-insensitively as a substring of `node.name` (default order: `mono-fallback`, then `input`, then `mic`), then by `priority.session` descending, then `priority.driver` descending, then `node.name` ascending. The candidate ranking applies even when the stock proposed mic is Pods.
- A Bluetooth output with `bluetooth_mic = "pods"` selects the `pods_input.*` microphone whose `pods.device.id` matches the sink's `device.id`, ignoring wrong-ID Pods mics and non-capture nodes. Never select BlueZ HFP (`bluez_input.*`), internal SCO (`api.bluez5.internal`), or any other Bluetooth node. If `bluetooth_mic = "none"`, do not select Pods or Bluetooth mics either.
- Safe fallback applies when the output has no same-device mic, the sink is unknown, Bluetooth has no matching Pods mic, or the configured sink is stale (below):
  - If the current default source (`default.audio.source`) is available and safe, keep it.
  - Otherwise choose the available safe microphone with the highest `priority.session`, then `priority.driver`.
  - Safe means a capture node that is not Bluetooth, not Pods, not internal SCO, and not a sink/monitor.
  - If no safe microphone exists and stock WirePlumber proposed a source, clear the selection (`selected-node = nil`) with priority `40000`. If there is no proposed source and no available source, leave the event untouched.
- When the output has no microphone of its own and stock WirePlumber's proposed source is already safe, leave the event untouched (`selected-node` and priority unchanged). If the stock proposed source is unsafe, replace it with the safe fallback above.
- If `default.configured.audio.sink` starts with `bluez_` and differs from `default.audio.sink`, do not follow the actual sink; apply the safe fallback instead.
- If `follow_output = false`, source selection is a no-op: leave the proposed selection, priority, metadata, and manual state unaffected.

### Stale configured source and manual picks

- A `default.configured.audio.source` metadata-changed event carries a manual user pick. Record it so it holds for the current output after the first output is known. Ignore boot replay before any output is known, and do not record it when `follow_output` or `sticky_manual_override` is false.
- A manual pick takes precedence over output following (after the stale `bluez_` configured-sink guard) while its mic is available and the output has not changed. A new/different output clears the pick; reselecting the same output does not. Clearing the configured source (`nil`/empty) clears the pick, and a vanished manual mic falls back to output following.
- When the policy selects a node (or explicitly clears) for a reason other than a manual override and a non-nil `default.configured.audio.source` differs from the choice, clear that key with `metadata:set(0, "default.configured.audio.source", nil, nil)`. WirePlumber drops a metadata write that repeats the stored value, so this clear is needed before the user can re-pick the same mic after an output switch. Do not clear it for a manual-override choice, when it already matches the choice, or when it is already nil. Do not store any pick in metadata and do not write any other metadata key.
- The policy only selects the default microphone. It must never move active capture streams and must never write volume or mute state except the single unmute rule below.

### Unmute on switch

- On a `default.audio.source` metadata-changed event, record the microphone name. Startup ends at the first non-empty default source; seeing no source before startup does not end startup.
- Only when `unmute_on_switch` is true and a non-empty microphone appears that differs from the previous default after startup, look up the node and `mixer-api`. If its stored volume reports `mute = true`, unmute it with `set-volume` and `mute = false`. Do not unmute at startup, on a repeated event for the same default mic, when the event carries no mic, or when `unmute_on_switch` is false.
- Never change the volume value. If the microphone is already unmuted, do not call `set-volume`. If the node or mixer is missing, do nothing. A later manual mute on the current default mic must stay muted.
