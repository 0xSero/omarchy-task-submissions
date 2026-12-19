# Harden the Alien Lights helper and Omarchy bar widget

The Alien Lights plugin in `/app` controls Alienware AW-ELC chassis lighting
through a small C helper (`alien-lights-ctl`) and a QML bar widget. The happy
path works, but real-world persistence, security, udev, and IPC defects remain.

Edit only these files:

- `/app/src/main.c`
- `/app/src/state.c`
- `/app/udev/99-alien-lights.rules`
- `/app/plugin/BarWidget.qml`

Everything else in `/app` (`Makefile`, `LICENSE`, `src/awelc.c`, `src/awelc.h`,
`src/state.h`, `plugin/manifest.json`, `plugin/i18n/en.json`) is baseline
material and is not copied into the separate verification container. Keep the
GPL-3.0-or-later notices and the plugin manifest/i18n/widget structure. Make
small incremental edits rather than replacing whole files in one tool call.

## Required behavior

1. **State machine and cache recovery**
   - `--simulate` supports `unknown`, `off`, `on`, `dim N` (`0..100`), and
     `toggle`.
   - `dim 0` collapses to `off` (`brightness: 0`); `dim 100` collapses to `on`
     (`brightness: 100`); `dim 1..99` stores `dim` and remembers `last_nonzero`.
   - `toggle` from `off`/`unknown` restores `last_nonzero` (defaulting safely to
     `100` when absent/invalid); toggling from any active state turns lights off.
   - Invalid commands/arguments exit nonzero and do not change the cache.
   - A missing or corrupt cache degrades to `unknown` and still lets commands
     such as `status`/`on` proceed.
   - Every `--json` invocation emits one JSON object. Verifier-visible fields
     include `ok`, `mode`, `brightness`, `last_nonzero`, and `persisted` (plus
     `present`, `simulated`, `zones`, `platform`, and `error` on failures).

2. **Persistence security and concurrency**
   - New state directory `0700`; state file `0600`.
   - Refuse a symlinked or foreign-owned state directory. Never follow a symlink
     for the state/lock path or clobber the target (safe replacement that leaves
     the target untouched is acceptable).
   - Persist atomically (private temp file, fsync, atomic replace; never leave a
     half-written cache).
   - Serialize mutations across processes with `flock` (lock file inside the
     state directory) so concurrent toggles cannot lose updates or corrupt state.
   - If hardware succeeds but the cache cannot be saved (for example, a
     read-only state directory as a regular user), exit `0` and emit JSON with
     `"ok": true` and `"persisted": false` while reporting the applied
     `mode`/`brightness`.

3. **udev rule**
   - Match only the AW-ELC controller on USB: `ATTR{idVendor}=="187c"`,
     `ATTR{idProduct}=="0550"`, `SUBSYSTEM=="usb"`.
   - Grant active desktop access with `TAG+="uaccess"` and `MODE="0660"`.
   - No `GROUP="plugdev"`, wildcards, or vendor-only USB matches.

4. **Plugin IPC/XSS safety**
   - Never invoke the helper through a shell string (`sh -c` or `bash -c`); use
     fixed argv arrays for `Process.command`, passing `helper`/`command` as
     arguments.
   - Error text must use `Text.PlainText` and be bounded to at most 200
     characters; never assign unbounded helper error text directly to the
     display string.
   - Preserve the manifest, translations, button/popup structure, JSON
     validation, and toggle/dim status behavior.

## Build and verification

The environment has `gcc`, `make`, `pkg-config`, and libusb headers installed
offline. `make` must build `/app/src/*.c` cleanly with `-Wall -Wextra`; the
reference repair also compiles warning-free with `-Werror`. No network,
hardware controller, or root prompt is needed for the tests.
