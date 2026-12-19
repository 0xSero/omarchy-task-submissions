On my Apple Silicon Mac, `omarchy update` upgrades the system packages and, near the end, runs `omarchy-update-boot` to check that the boot files will boot the upgraded system. It offers a reboot only once that check passes.

Last week a migration failed right after a kernel upgrade: the update printed its usual "Something went wrong" message and stopped. Another time I pressed Ctrl-C while AUR packages were building and it just stopped. Both times the new kernel was installed, the boot check never ran, and nothing told me so. I rebooted.

Fix `/app/bin/omarchy-update`. When the update stops after the system packages were upgraded but before the boot check finished, it must print the catalog message `update.bootUnchecked` (in `/app/default/i18n/en/cli.json`, with `%1` replaced by the plain words `omarchy update`, as `update.bootUnverified` is) to stderr, once.

Everything else must keep working:

- The update exits with the same status as before: the failed step's status, or 129, 130 or 143 for a hangup, Ctrl-C or termination.
- A failed step is still reported with the usual failure message; a signal or a failed boot check still print no such message.
- No such warning when the update completes, when the update stops before or during the system package upgrade, once the boot check has run (a failed check has its own message), or on a platform without a boot check (`omarchy-lifecycle-dispatch --resolve update-verify` prints nothing there).
- After a step fails or a signal arrives, the update must not run the boot check or call `sudo`.

Every other command in `/app/bin` is a stand-in that logs its calls; its header explains how to make a step fail or send a signal, for example `FAIL_STEP=omarchy-migrate bash /app/bin/omarchy-update -y`. Only `/app/bin/omarchy-update` is graded.
