Omarchy's Windows installer is missing on Arm. Even a manually prepared Arm VM can fail on launch with an unsupported RTC option. Make installation and reuse work without losing users' Compose settings.

Edit only `/app/windows.py` and `/app/compose.py`. This is a synthetic, offline model: `root` is an existing `pathlib.Path` directory, `arch` a string and `kvm` a boolean. Use only Python's standard library. Do not probe the host or run a VM. Keep these two public functions in `windows.py`:

- `menu(root, arch)` returns `"hidden"` except on `x86_64` and `aarch64`. On either supported CPU return `"disabled"` if `compose.json` exists in `root`, otherwise `"enabled"`.
- `run(root, arch, kvm, action)` handles `"install"` and `"launch"`. For either action return `"unsupported"` on other CPUs, then check KVM: if unavailable return `"need-bios"` on x86 or `"need-el2"` on Arm. These checks take precedence over all profile handling.

Without `compose.json`, launch returns `"not-installed"`. Install creates the starter's default profile with the native `x-guest-arch` and RTC arguments below, returning `"installed"`. Keep the same multi-architecture image and all other defaults.

With a profile, both actions must safely reuse it. Return `"reused"` for install or `"launched"` for launch on success:

1. Expect a UTF-8 JSON object. Its top-level `x-guest-arch` records the disk architecture (absent means legacy `x86_64`). If it differs from `arch`, return `"foreign-guest"` before inspecting services.
2. `services.windows.environment` must be an object or a list of strings. `ARGUMENTS` is a string, or a single `ARGUMENTS=...` entry in list form. A bare or repeated `ARGUMENTS` list entry is invalid. If absent, start with empty arguments and append the setting.
3. Interpret arguments as POSIX shell words (`shlex.split`), never as commands. Allow at most one `-rtc VALUE` pair, not `-rtc=VALUE`. VALUE contains comma-separated `name=value` fields with nonempty parts, split at the first `=`. Preserve all other words and their order. Update the pair in place or append it if missing.
4. Preserve RTC fields in order except for `driftfix`. Append missing `base=localtime`, then missing `clock=host`. Only on x86 append one final `driftfix=slew`; Arm must have no `driftfix` field.

Return `"invalid"` for malformed profiles, quoting or RTC syntax. Preserve all data outside the target setting, including list order and representation. Compare arguments by words: do not rewrite correct files. Menu calls and errors must leave the directory untouched. Never change other files.
