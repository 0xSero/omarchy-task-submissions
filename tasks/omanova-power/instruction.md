# OMANOVA keeps calculating the sky behind a sleeping display

My Omarchy laptop keeps doing wallpaper work with the screen off.
Turning animation down to Still also made live sky markers freeze.
After docking, the wrong display sometimes decides whether work resumes.

Repair /app/policy.py and /app/wallpaper.py. This deterministic adapter
models one Mission Control wallpaper per output. No real time, hardware
or subprocesses. Preserve the Wallpaper(output) API. Each tick, refresh
or done call returns a list of action tuples in order. Never edit the
supplied snapshots or share state between outputs.

## tick(options, supplies, monitors)

Each tick supplies fresh settings and a list of Linux power-supply dicts.
frameRate accepts integer 0 (Still), 5, 15 or 30, default 30. batteryRate
accepts -1 (no limit), 0 or 5, default 5. Missing or invalid values use
defaults. Cap the chosen rate only while any Battery with scope other
than Device reports status Discharging. A missing scope counts as system.
The boolean paused option defaults to false and suppresses all work.

monitors is a decoded Hyprland snapshot or None on a failed read. Only
a matching name with boolean or numeric 0/1 dpmsStatus can change the
remembered display state. On missing or invalid data retain the previous
display decision (initially awake), but still apply current settings.
In a valid snapshot, suspend for any of these reasons:

* the target output has DPMS off
* any monitor lists LOCK in solitaryBlockedBy (session-wide)
* the target's solitary string is a nonzero hexadecimal window address
  (optional 0x prefix). Zero, absent and malformed addresses mean uncovered.

## Wallpaper actions

The adapter starts inactive at 0 fps. The first tick can activate it.
On every tick first emit ("fps", rate) only if the effective animation
rate changes. Inactive means suspended or paused, with rate 0.

* On entry to active, request fresh sky data immediately, even in Still.
  Emit ("poll", id) with consecutive per-output integers starting at 1.
  Further active ticks, including rate changes, must not request extra data.
* refresh() models a periodic timer. Poll only while active and idle.
* On entry to inactive emit ("cancel", id) for any outstanding job and
  retire it immediately. No background polls until active again.
* done(id) models an asynchronous completion. Emit ("paint", id) once
  for the current job and clear it. Ignore stale or duplicate completions
  without clearing a newer job.

For a first awake tick with default settings on AC expect
[("fps", 30), ("poll", 1)]. Switching to Still before done(1) must
stop animation but still let that result paint.
