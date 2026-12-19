# My laptop forgets performance after a hot unplug

An Omarchy plugin layers a thermal limit on the AC and battery preferences
used by omarchy-powerprofiles-set. After a hot unplug I sometimes get stuck
at 60%, and sometimes the bar says performance while the CPU is still capped.
Fix tick(root, event, device) in /app/repair.py using the standard library.
The caller may restart the plugin between any two ticks.

root is an existing private Path, initially empty. Persist your own state
there. Each event is a dict with boot (string), now (integer seconds since
boot, nondecreasing within a boot), source ("ac", "battery", or None if
UPower was unavailable), temp (integer Celsius or None), and request (one
of the three profile strings or None). The input is read-only.

* Defaults are performance on AC and balanced on battery. Save a request
  for the current known source, even while limited or if a device write
  fails. Ignore requests with unknown source. Use the last known source on
  that boot during outages, or balanced if none. Saved choices survive boots.
* At 82 C or higher force power-saver through the next 120 seconds. Each hot
  sample renews the deadline. Release on the first reading below 82 at or
  after that deadline. Missing readings neither start nor release a hold.
  A new boot clears the hold and the remembered live source before handling
  its first event. Holds never edit preferences.
* device.read() returns a fresh dict of actual values, which can drift
  independently. Targets are defined in TARGETS. device.write(key, value)
  returns True on success or False with no change. Write only differences.
  Tighten a ceiling before changing profile or EPP. Relax it last. If both
  profile and EPP need changing, change profile first. A successful profile
  write also resets EPP to "balance_power", including when it was correct.
  Reconcile against that effect. Stop at the first failure, retain successful
  changes and retry from live values on the next event using the latest intent.
* Refresh the Omarchy bar exactly once via device.refresh() after convergence
  if any successful write has occurred since the last refresh, including
  before a failure or process restart. A reboot discards pending refreshes.
  Don't refresh on a failed tick. Return the target profile name on success
  and None on failure. No crashes inside tick or concurrent invocations.
