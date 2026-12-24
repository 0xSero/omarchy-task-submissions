# Battery Charge Limit & Power Panel Desync

On several Omarchy laptops, the battery charge limit CLI (`/app/bin/omarchy-battery-limit`) and the power panel's status feed (`/app/bin/omarchy-battery-status --shell`) disagree with each other and with the kernel:

1. **Peripheral batteries poison detection:** Pairing a wireless mouse or keyboard exposes `/org/freedesktop/UPower/devices/battery_hidpp_*` devices with `PowerSupply = false` (`power supply: no`). Both scripts pick up non-power-supply batteries instead of limiting themselves to system batteries (`PowerSupply == true` / `power supply: yes`).
2. **UPower lies when the kernel refuses a threshold write:** On laptops with sysfs `charge_control_end_threshold` under `$OMARCHY_POWER_SUPPLY_PATH/<NativePath>/`, UPower 1.91+ can report `ChargeThresholdEnabled = true` (`charge-threshold-enabled: yes`) and hwdb defaults (`75%`/`80%`) even when the kernel driver rejected the write and sysfs still reads `100`.
   - When `charge_control_end_threshold` exists and is readable, a value `0 < end < 100` is the ground truth for enabled; `100` (or `0`) means disabled, regardless of what UPower claims.
   - When no `charge_control_end_threshold` file exists (e.g., firmware-only conservation mode), fall back to UPower (`ChargeThresholdEnabled` via `busctl`, or `charge-threshold-enabled` / `busctl` for `firmware` mode).
3. **Dual-battery and `top-up-once` state machine bugs:**
   - On dual-battery laptops (e.g., `BAT0` + `BAT1`), `omarchy-battery-limit status` must report `on` only when **all** supported system batteries are enabled, `mixed` when **some** (but not all) are enabled, `once` when none are enabled and `$OMARCHY_BATTERY_STATE_DIR/top-up-once` exists, `off` when none are enabled and no marker exists, and `unsupported` when no supported system battery exists.
   - `omarchy-battery-limit on`, `off`, `once`, and `toggle` must verify after each `busctl call ... EnableChargeThreshold` that the threshold actually took effect (using the sysfs-first rule). If any battery refuses the change, exit non-zero **without** creating or deleting `top-up-once` and **without** calling `omarchy-shell`.
   - `toggle` must turn the limit `off` (and remove `top-up-once`) when the effective state is `on` **or** `once`, and turn the limit `on` (and remove `top-up-once`) when the state is `off` or `mixed`.
   - `on` and `off` must remove any stale `top-up-once` marker after succeeding. `once` must disable the threshold on all supported system batteries, then write `$OMARCHY_BATTERY_STATE_DIR/top-up-once`.
4. **Power panel (`omarchy-battery-status --shell`) must stay consistent:**
   - Select the first `/battery_` device from `upower -e` with `power supply: yes`.
   - Compute `limit_state` (`on`, `off`, `once`), `limit_mode` (`firmware` when `ChargeThresholdSettingsSupported` is `4`, else `threshold`), `limit_end`, and `limit_start` using sysfs ground truth whenever `charge_control_end_threshold` is readable, falling back to UPower/D-Bus only when sysfs has no threshold file.
   - Preserve the tab-delimited `key\tvalue` output format for `--shell` and the existing CLI flags/exit codes of both scripts.

## Workspace & Repro

- Scripts to repair: `/app/bin/omarchy-battery-limit` and `/app/bin/omarchy-battery-status`
- A local reproduction harness is included at `/app/fixtures/run-repro.sh` (you may run it to observe the failures; tests run in a separate verifier environment with fresh mocks and varied battery topologies).
