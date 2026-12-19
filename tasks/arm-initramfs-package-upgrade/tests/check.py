"""Independently stage the submitted recipes and check the package contract."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path(sys.argv[1] if len(sys.argv) > 1 else "/app").resolve()
HOOK = "etc/mkinitcpio.conf.d/omarchy_hooks.conf"
MODULE = "etc/mkinitcpio.conf.d/thunderbolt_module.conf"
BOOT_FILES = {HOOK, MODULE}
LIMINE = {"limine", "limine-mkinitcpio-hook", "limine-snapper-sync"}
RUNTIME_DEPS = {
    "omarchy-keyring", "omarchy-settings=4.0.0", "snapper", "hyprland",
    "quickshell", "uwsm", "sddm", "pipewire", "wireplumber",
}
SETTINGS_DEPS = {"bash", "curl", "gum", "hicolor-icon-theme", "plymouth"}
COMMON_BACKUP = {
    "etc/fastfetch/config.jsonc",
    "etc/limine-entry-tool.d/omarchy-defaults.conf",
    "etc/systemd/logind.conf.d/10-ignore-power-button.conf",
    "etc/sddm.conf.d/10-theme.conf",
}

# A separate build harness rather than invoking the agent-visible reproduction.
BUILD = r"""
set -e
recipe=$1
export CARCH=$2
srcdir=$3
pkgdir=$4
metadata=$5
source "$recipe"
target_depends="depends_$CARCH"
target_elements="${target_depends}[@]"
printf '%s\n' "${depends[@]}" "${!target_elements}" | sed '/^$/d' > "$metadata/dependencies"
printf '%s\n' "${backup[@]}" | sed '/^$/d' > "$metadata/backup"
package
"""


def require(condition, detail):
    if not condition:
        raise AssertionError(detail)


def snapshot(root):
    return {str(p.relative_to(root)): p.read_bytes()
            for p in root.rglob("*") if p.is_file()}


def fixture(root, variant):
    files = {
        HOOK: "HOOKS=(base udev keyboard block encrypt filesystems fsck btrfs-overlayfs)\n",
        MODULE: "MODULES+=(thunderbolt)\n",
        # Unrelated initramfs settings must survive even on ARM.
        "etc/mkinitcpio.conf.d/90-local-compression.conf": f'COMPRESSION="{variant}"\n',
        "etc/fastfetch/config.jsonc": f'{{"logo":"{variant}"}}\n',
        "etc/limine-entry-tool.d/omarchy-defaults.conf": f'KERNEL_CMDLINE="quiet {variant}"\n',
        "etc/systemd/logind.conf.d/10-ignore-power-button.conf": "[Login]\nHandlePowerKey=ignore\n",
        "etc/sddm.conf.d/10-theme.conf": f"[Theme]\nCurrent={variant}\n",
        "etc/security/extra-policy.conf": f"# {variant} policy\n",
        "config/hypr/hyprland.lua": f"-- {variant} desktop settings\n",
        "default/snapper/root": f'SUBVOLUME="/"\n# {variant}\n',
        "bin/omarchy-shell": f"#!/bin/bash\n# {variant}\n",
        f"migrations/{variant}.sh": "#!/bin/bash\nexit 0\n",
    }
    for name, contents in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
    return snapshot(root)


def stage(work, name, target, host, source):
    label = f"{target}-{name}"
    root = work / label / "package"
    meta = work / label / "metadata"
    root.mkdir(parents=True)
    meta.mkdir()
    fake_bin = work / "fake-bin"
    fake_bin.mkdir(exist_ok=True)
    uname = fake_bin / "uname"
    uname.write_text(f"#!/bin/bash\nif [[ $1 == -m ]]; then echo {host}; else exec /usr/bin/uname \"$@\"; fi\n")
    uname.chmod(0o755)
    env = {"PATH": f"{fake_bin}:{os.defpath}", "HOME": str(work)}
    subprocess.run(
        ["bash", "-c", BUILD, "build", str(APP / "recipes" / name / "PKGBUILD"),
         target, str(source.parent), str(root), str(meta)],
        cwd=work, env=env, check=True, timeout=10,
    )
    deps = (meta / "dependencies").read_text().splitlines()
    backup = (meta / "backup").read_text().splitlines()
    return set(deps), set(backup), snapshot(root)


def verify_target(work, source, original, target):
    # Native build-host detection is deliberately misleading during a cross-build.
    host = "x86_64" if target == "aarch64" else "aarch64"
    x86 = target == "x86_64"
    runtime_deps, _, runtime = stage(work, "omarchy", target, host, source)
    expected_runtime = RUNTIME_DEPS | (LIMINE if x86 else set())
    require(runtime_deps == expected_runtime, f"{target}: wrong runtime dependencies: {runtime_deps ^ expected_runtime}")
    expected_runtime_files = {
        "usr/bin/" + name.removeprefix("bin/"): data
        for name, data in original.items() if name.startswith("bin/")
    }
    expected_runtime_files.update({
        "usr/share/omarchy/" + name: data
        for name, data in original.items() if name.startswith("migrations/")
    })
    require(runtime == expected_runtime_files, f"{target}: runtime payload changed")

    settings_deps, backup, settings = stage(work, "omarchy-settings", target, host, source)
    require(settings_deps == SETTINGS_DEPS, f"{target}: settings dependency list changed")
    expected_backup = COMMON_BACKUP | (BOOT_FILES if x86 else set())
    require(backup == expected_backup, f"{target}: wrong backup paths: {backup ^ expected_backup}")
    require(backup <= settings.keys(), f"{target}: backup metadata names absent files")
    expected = {name: data for name, data in original.items()
                if name.startswith("etc/") and (x86 or name not in BOOT_FILES)}
    expected.update({
        "etc/skel/.config/" + name.removeprefix("config/"): data
        for name, data in original.items() if name.startswith("config/")
    })
    expected["etc/snapper/config-templates/omarchy"] = original["default/snapper/root"]
    require(settings == expected, f"{target}: settings files missing, extra, or altered: {settings.keys() ^ expected.keys()}")
    require(snapshot(source) == original, f"{target}: shared source tree was mutated")


def main():
    # Build both ways from the same source, reversing order and varying
    # unrelated payloads to catch source-tree mutation and fixed fixtures.
    for variant, order in [
        ("zstd", ("aarch64", "x86_64")),
        ("lz4", ("x86_64", "aarch64")),
    ]:
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            source = work / "src" / "omarchy"
            original = fixture(source, variant)
            for target in order:
                verify_target(work, source, original, target)
    print("Both architectures passed, in both build orders.")


if __name__ == "__main__":
    main()
