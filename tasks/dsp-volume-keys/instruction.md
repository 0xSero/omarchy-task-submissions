Pressing Volume Down in Omarchy with Studio selected lowers the headphones, even though Studio plays through the speakers. After a manual reroute the volume badge can disagree with both devices. On a separate desk a quiet left channel gets just as loud as the right.

Fix `/app/sink.py` and `/app/keys.py` in this reduced version of the output controls. Run `dbus-run-session -- python /app/example.py` for a private PipeWire desk with silent null devices. Append `--shell` to inspect the running graph. No hardware, screen or network is required.

* `python /app/sink.py [NAME]` prints just the terminal sink name and a newline. An explicit name previews that output without selecting it. With no argument use the current default. Lookups must have no side effects.
* `python /app/keys.py raise|lower|mute-toggle` acts on that terminal for the current default. Print one line for the OSD, `NAME PERCENT muted` or `NAME PERCENT live`, using the resulting mute flag and peak volume (integer percent without a % sign, even while muted).
* Fail with nonzero status, no stdout and no changes for invalid requests or an unresolved route. Never move streams, switch defaults or touch any other gain or mute flag. There is no debounce in this exercise.

The desk uses pactl's sink names and indices. Names starting with `alsa_output.` or `bluez_output.` denote hardware here. Each remaining sink in the selected path must have exactly one playback stream (sink input) with the same nonempty `node.link-group`. Follow where it plays **now**, through any other effects. Preset names need not resemble stream names. A partial reload may leave an unmatched or ambiguous group. Unrelated broken groups shouldn't block a valid route. The desk is stable within one invocation. It can change between invocations.

A step is five percentage points from the loudest channel's displayed whole percent, bounded below at zero for lower and above at 100 for raise. A raise at or above raw full scale leaves levels intact. Step actions always unmute. Mute-toggle flips only the mute flag. Preserve the channel ratios, including silent channels. When raising a completely silent pair, lift both equally.

Use 65536 raw units for 100%. Round the displayed peak to the nearest percent, half up. For a step, truncate the new percentage to whole raw units, then scale each channel to the new peak, rounding to the nearest raw unit. The check allows a unit of mixer rounding. Outputs on this desk are stereo.
