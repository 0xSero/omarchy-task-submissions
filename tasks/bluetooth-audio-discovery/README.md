# Bluetooth audio discovery

Source: [Omarchy issue #7384](https://github.com/omacom/omarchy/issues/7384)
and [PR #7385](https://github.com/omacom/omarchy/pull/7385).

The bug was observed with A2DP playback on an Intel MacBookPro14,1.
The starting Panel.qml, Model.js, English shell strings and MIT license
are byte-for-byte copies from the PR base commit
`bffab22703fb6265fb432265c59abd5f5d6cdb42`.
The oracle applies the Panel.qml and translation changes from the PR head
`58b66766f53333d94df69cc62c6366e63cc2480c`.
The original upstream directory structure is flattened into /app.

The fixture uses Qt 6.8.3 and an offscreen QtQuick window. It substitutes
only the Quickshell service interfaces and Omarchy UI components needed
to load the original panel. Timers, bindings, signals, JavaScript functions
and the actual MouseArea event handling execute in Qt. BlueZ discovery
writes are logged and confirmations are explicitly injected by the test.
PipeWire node metadata can be hidden until the object tracker subscribes.
The synthetic addresses and names are unrelated to the actual MacBook.

The verifier uses the existing cursor methods for keyboard interaction and
Qt mouse events for pointer interaction. It checks normal discovery,
non-default audio, late start confirmations, manual stop persistence,
close/reopen, adapter power and existing device actions. It checks
observable state and commands rather than comparing the submission to the
reference patch. Actual RF or acoustic behavior must be confirmed on hardware.

From the submission repository root run:

```sh
python3 .github/check.py tasks/bluetooth-audio-discovery
```

This checks both Harbor agents, with rewards of 0 for nop and 1 for oracle.
