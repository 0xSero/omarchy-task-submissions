Since the update on 5 November my dual-boot laptop boots straight into
Omarchy. I never see the boot menu any more, and Windows used to be in it.
Windows itself is fine: its bootloader is still on the ESP, which is mounted at
`/boot`.

Fix it so that:

- the Limine menu shows on every boot and waits between 3 and 30 seconds
  before it starts Omarchy, which stays the default entry;
- the menu offers Windows Boot Manager, exactly once;
- it stays that way after future kernel updates (they run `limine-update`)
  and when Omarchy runs its migrations in `/usr/share/omarchy/migrations/`
  again;
- the Omarchy entries, the kernel command line and the other bootloader
  settings keep working as they do now.

Files under `/usr` belong to packages and are replaced by updates. The grader
starts from freshly installed packages and keeps your changes to the
configuration in `/etc` and `/boot`.
