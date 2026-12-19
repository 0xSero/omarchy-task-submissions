# Bluetooth discovery interrupts audio

On an Intel MacBookPro14,1 running Omarchy, a connected Bluetooth headset plays normally until I open the Bluetooth panel. The radio immediately starts discovering nearby devices. Music stutters, even though the audio stream remains connected. Closing the panel settles the scan.

Repair the Bluetooth panel in `/app/Panel.qml` and, if needed, its existing `Model.js` and English strings in `shell.json`.

- With a Bluetooth audio sink connected, opening the panel should protect playback by default. Display an Audio protected status and a keyboard- and pointer-accessible Scan anyway action.
- Let the user explicitly scan anyway, warn that the one-time scan may interrupt audio, and offer Stop scanning. A manual stop must persist for the current panel session even if an audio sink transiently disappears.
- If a Bluetooth audio sink appears during automatic discovery, stop the panel's scan. Handle a StartDiscovery acknowledgement that arrives after protection or a manual stop takes effect.
- Closing and reopening the panel resets the manual override. Closing must still settle an outstanding scan, including a delayed confirmation. Turning Bluetooth off must clear the override.
- Preserve automatic discovery and retry when no Bluetooth audio sink is connected, normal device actions, and the existing discovery cleanup on close.

The offline image includes the original panel and matching-device helper, synthetic QML modules in `/app/qml`, and `python /app/reproduce.py` to demonstrate the failure using a real Qt QML engine. The mocks model asynchronous discovery acknowledgements and lazily populated PipeWire metadata. They do not simulate actual radio transmissions. Save the repair in the three application files listed above. The separate verifier will supply its own event sequences.
