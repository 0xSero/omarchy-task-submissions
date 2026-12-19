An Omarchy Bluetooth audio plugin fails in six related ways across multi-adapter
hosts, reconnects, cancelled connections, and PipeWire profile switches:

1. On machines with two Bluetooth adapters (`hci0` and `hci1`) that both know
   the same headset MAC address, forgetting the `hci1` entry removes the pairing
   from `hci0` instead (or falls back to another adapter if the selected object
   disappeared).
2. Clicking "Use for audio" on a Bluetooth headset can select a same-named USB
   ALSA microphone or speaker instead of the headset's PipeWire Bluetooth nodes.
3. Reconnecting an already-paired device silently turns `Trusted` back on even
   when the user explicitly disabled it. Conversely, when pairing succeeds
   without BlueZ saving a bond (`Paired=false`, `Bonded=false`), setting
   `Trusted=true` traps subsequent retries in a `Connect` authentication loop
   instead of re-pairing.
4. Two overlapping device mutations can race across helper restarts because no
   cross-process lock serializes them.
5. Cancelling an in-flight `pair` or `connect` via `SIGTERM` always exits `130`
   even when BlueZ rejects the cleanup `Disconnect`, hiding that the original
   connection's final state is unknown.
6. During a switch to a playback-only profile (`expected_sources=0`), failed
   `pactl list sources` reads are treated as an empty list, so two transient
   read failures satisfy the stability check and falsely confirm the profile
   while the old microphone is still active.

Fix `/app/lib/bluetooth_select.py`, `/app/bin/bluetooth-device-action`, and
`/app/bin/audio-profile-set`.

Contracts and invariants:

- `/app/lib/bluetooth_select.py`:
  - `resolve_device_action(rows, selected_object_path, action)` must resolve
    strictly by `object_path` and return `None` if that object is gone.
  - `select_audio_endpoints(device, sinks, sources)` returns
    `{"sink": ..., "source": ...}` (each a matching node dict or `None`). Search
    all candidates for an exact Bluetooth identity match first; allow a display
    name fallback only for a single unambiguous Bluetooth candidate, and never
    return an ALSA/USB node.
  - `choose_retry_action(device, auth_failed=False)` must choose `"pair"` when
    the device has no active pairing/bond (including `trusted=True` with
    `paired=False, bonded=False`) or when authentication failed without a bond,
    and `"connect"` when the device is paired/bonded.
- `/app/bin/bluetooth-device-action <pair|connect|disconnect|forget> <object_path> [address]`:
  - Serialize mutations across processes with a lock file in
    `${XDG_RUNTIME_DIR:-/tmp}/omarchy-bluetooth-mutation.lock` without leaking
    the lock descriptor to child commands.
  - `forget` must call `org.bluez.Adapter1 RemoveDevice` on the adapter parsed
    from `<object_path>`, never a hardcoded adapter.
  - `connect` must preserve the existing `Trusted` property. `pair` must check
    `org.bluez.Device1 Bonded` via `busctl get-property` (`b true`/`b false`)
    after `Pair` succeeds, set `Trusted` to `true` only when `Bonded` is
    `true`, and then call `Connect`.
  - On `INT`/`TERM`/`HUP` after a `pair` or `connect` BlueZ call has started,
    terminate and reap the active child, run `CancelPairing` (for `pair`) and
    `Disconnect`, and exit `130` if `Disconnect` succeeded or reported that the
    device is already disconnected/absent (`NotConnected`, `DoesNotExist`,
    `UnknownObject`). If `Disconnect` fails for any other reason, write an error
    to stderr and exit `131`.
- `/app/bin/audio-profile-set <card_name> <target_profile> <expected_sinks> <expected_sources>`:
  - Match endpoints to the card by `properties["device.name"]` when present,
    falling back to numeric `card` index only when `device.name` is empty.
  - Require successful, valid-JSON `cards`, `sinks`, and `sources` reads on
    every confirmation tick; any read failure must reset the stability streak
    instead of counting as zero endpoints.
  - On confirmation timeout or failure, restore the previous card profile and
    unmute endpoints that were unmuted before the switch, then exit non-zero.
  - Preserve healthy switches: mute unmuted endpoints during the switch, confirm
    two consecutive matching ticks, restore unmuted endpoints, and exit `0`.
