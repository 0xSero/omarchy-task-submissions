The power panel says this laptop is on battery while it is charging over USB-C, and the charge limit never shows as holding. After a short lid close, or after the machine sleeps while plugged in, Deep sleep and Stand-by turn into dashes even though a real battery sleep is still in the history.

Fix `/app/bin/omarchy-battery-status` and `/app/bin/omarchy-sleep-stats`.

Keep ordinary Mains adapters and on-battery discharge working. A USB device that draws power from the laptop is not the charger. Sleep drain should still appear after a real battery sleep, and should stay blank when nothing usable is available.

Both scripts already read `OMARCHY_POWER_SUPPLY_PATH`, `OMARCHY_SLEEP_RUN_DIR`, `OMARCHY_SLEEP_STATE_DIR`, and the other path overrides. `upower` is on `PATH`. A sample USB-C sysfs tree is under `/app/fixtures`.
