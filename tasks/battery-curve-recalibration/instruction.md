My laptop's battery firmware lies about its charge, so I use a bar widget that
works the percentage out from voltage. It logs every discharge, and
`recalibrate.py --apply` refits the curve from that log. Neither half can be
trusted right now:

- Recalibrating on `/app/data/discharge.csv` gives 22.24 Wh. Only two drains in
  there ran from full to empty, and each delivered about 23 Wh. The others were
  cut short, or interrupted by the charger or by sleep.
- A drain with an uneven load can leave voltages in the table that go up as the
  charge goes down, and the gauge then jumps around.
- `--apply` says it updated the curve, but the bar keeps the old one until I
  restart the shell.
- With two monitors, every minute lands in my live log twice. The bar creates
  one widget per monitor.

Fix this in `/app/plugin/Curve.js`, `/app/plugin/BarWidget.qml` and
`/app/plugin/recalibrate.py`, without adding files.

**Calibration**

- This pack is full at 12.500 V and empty at 9.000 V, open-circuit. That doesn't
  change when the curve is refitted. Only a single uninterrupted run that covers
  the whole range may be used, and it must still deliver at least 10 Wh. If there
  isn't one, leave `Curve.js` alone.
- Rows are normally a minute apart. If more than 90 seconds pass between two
  rows, something went unrecorded, and the run ends there.
- The table keeps its 21 steps from 100% to 0%, with every voltage lower than
  the one before.

**Logging**

- However many monitors are attached, write one row per minute on battery and
  none on AC. Unplugging or adding a monitor must not stop the log or split the
  run.
- Add `session_id` as the last CSV column. It stays the same for one
  uninterrupted run. Plugging in the charger ends the run, even if only one
  monitor's widget polled while it was connected. So does a hole of more than 30
  seconds between the 15-second battery polls. Never reuse an id for a later run,
  even after a shell restart.
- My live log, `~/.local/share/real-battery/discharge.csv`, still has the old
  six columns. Keep its rows and carry on in the same file. Rows without a
  `session_id` can't prove they were uninterrupted, so don't calibrate from them.

The percentage, time remaining and charging display already work and should stay
as they are. So should the `--log`, `--curve` and `--apply` options, the dry run
without `--apply`, and taking the median when there are several full drains.
`Curve.js` is also read elsewhere, so keep `interpolatePct`, `estimatePct`,
`TOTAL_WH` and `CURVE` compatible with what's there now.

There's no desktop in this sandbox, but Python and Node are installed, and
`omarchy-shell` is a stand-in that logs the calls it accepts.
