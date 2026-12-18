"""Separate, offline verifier for omarchy-security-secure-boot (PR #21745).

Verifies UEFI Audit Mode enrollment, Platform Key (PK) guards, configured
wiped-key re-enrollment, and a parametric state-machine sweep over
(SetupMode, AuditMode, SecureBoot, PK, ca_enrolled, sbctl_keys).
"""

import itertools
import os
import pwd
import shutil
import subprocess
from pathlib import Path

SCRIPT = "/app/omarchy/bin/omarchy-security-secure-boot"
GUID = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
WORK = Path("/logs/verifier/cases")


def write_efivar(root: Path, name: str, val: int) -> None:
    d = root / "sys/firmware/efi/efivars"
    d.mkdir(parents=True, exist_ok=True)
    # 4-byte UEFI attribute header + 1-byte boolean value
    (d / f"{name}-{GUID}").write_bytes(bytes([0x06, 0x00, 0x00, 0x00, val]))


def write_pk(root: Path) -> None:
    d = root / "sys/firmware/efi/efivars"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"PK-{GUID}").write_bytes(b"\x06\x00\x00\x00PKDATA")


def write_sbctl_keys(root: Path, layout: str = "var/lib/sbctl/keys") -> None:
    for sub in ("PK", "KEK"):
        d = root / layout / sub
        d.mkdir(parents=True, exist_ok=True)
        (d / f"{sub}.key").write_text("dummy-key\n")


def chown_tree(path: Path, uid: int, gid: int) -> None:
    for p in [path, *path.rglob("*")]:
        os.chown(p, uid, gid)


class Case:
    def __init__(self, name: str):
        self.name = name
        self.dir = WORK / name
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.root = self.dir / "root"
        self.home = self.dir / "home"
        self.root.mkdir(parents=True)
        self.home.mkdir(parents=True)
        self.calls_log = self.dir / "calls.log"
        self.confirm_idx = self.dir / "confirm.idx"
        self.calls_log.write_text("")

    def run(
        self,
        status_mode: str = "clean",
        confirm_answers: str = "yes,yes",
        choose: str = "",
    ) -> tuple[subprocess.CompletedProcess, list[str]]:
        if self.confirm_idx.exists():
            self.confirm_idx.unlink()
        self.calls_log.write_text("")

        demo = pwd.getpwnam("demo")
        chown_tree(self.dir, demo.pw_uid, demo.pw_gid)

        env = {
            "HOME": str(self.home),
            "USER": "demo",
            "OMARCHY_PATH": "/app/omarchy",
            "OMARCHY_SECURE_BOOT_TEST_ROOT": str(self.root),
            "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin",
            "SB_CALLS_LOG": str(self.calls_log),
            "SB_CONFIRM_ANSWERS": confirm_answers,
            "SB_CONFIRM_IDX": str(self.confirm_idx),
            "SB_STATUS_MODE": status_mode,
            "LANG": "C.UTF-8",
        }
        if choose:
            env["SB_CHOOSE"] = choose

        res = subprocess.run(
            ["/bin/bash", SCRIPT],
            env=env,
            user="demo",
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15.0,
        )
        calls = self.calls_log.read_text().splitlines() if self.calls_log.exists() else []
        return res, calls


def test_audit_mode_enrollment() -> None:
    # 1a. SetupMode absent, SecureBoot=0, no PK -> enrolls and uses normal reboot
    c = Case("audit-setupmode-absent")
    write_efivar(c.root, "SecureBoot", 0)
    res, calls = c.run(confirm_answers="yes,yes")
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert "omarchy-boot-secure enable --yes" in calls, f"{c.name}: did not enroll: {calls}"
    assert "omarchy-system reboot" in calls, f"{c.name}: expected normal reboot, got {calls}"
    assert "omarchy-system firmware" not in calls, f"{c.name}: wrongly requested firmware reboot: {calls}"
    print(f"PASS {c.name}")

    # 1b. SetupMode=0, AuditMode=1, SecureBoot=0, no PK -> enrolls and uses normal reboot
    c = Case("audit-explicit-flag")
    write_efivar(c.root, "SetupMode", 0)
    write_efivar(c.root, "AuditMode", 1)
    write_efivar(c.root, "SecureBoot", 0)
    res, calls = c.run(confirm_answers="yes,yes")
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert "omarchy-boot-secure enable --yes" in calls, f"{c.name}: did not enroll: {calls}"
    assert "omarchy-system reboot" in calls, f"{c.name}: expected normal reboot, got {calls}"
    assert "omarchy-system firmware" not in calls, f"{c.name}: wrongly requested firmware reboot: {calls}"
    print(f"PASS {c.name}")


def test_audit_negative_guards() -> None:
    # 2a. PK present + SetupMode absent + local sbctl keys (no CA) -> MUST NOT enroll
    c = Case("no-audit-pk-and-sbctl")
    write_efivar(c.root, "SecureBoot", 0)
    write_pk(c.root)
    write_sbctl_keys(c.root)
    res, calls = c.run(confirm_answers="yes")
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert "omarchy-boot-secure enable --yes" not in calls, (
        f"{c.name}: must not enroll with PK present and SetupMode absent: {calls}"
    )
    assert "omarchy-system firmware" in calls, f"{c.name}: expected UEFI firmware reboot prompt: {calls}"
    print(f"PASS {c.name}")

    # 2b. SecureBoot=1 + SetupMode absent + no PK + CA enrolled -> MUST NOT enroll
    c = Case("no-audit-enforcing-no-pk")
    write_efivar(c.root, "SecureBoot", 1)
    res, calls = c.run(status_mode="ca-enrolled", confirm_answers="yes")
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert "omarchy-boot-secure enable --yes" not in calls, (
        f"{c.name}: must not enroll when SecureBoot=1 and SetupMode/PK are absent: {calls}"
    )
    assert "omarchy-system firmware" in calls, f"{c.name}: expected firmware reboot guidance: {calls}"
    print(f"PASS {c.name}")

    # 2c. SetupMode=0 + AuditMode=1 + SecureBoot=0 + PK present -> MUST NOT enroll
    c = Case("no-audit-flag-with-pk")
    write_efivar(c.root, "SetupMode", 0)
    write_efivar(c.root, "AuditMode", 1)
    write_efivar(c.root, "SecureBoot", 0)
    write_pk(c.root)
    res, calls = c.run(confirm_answers="yes")
    assert res.returncode == 0
    assert "omarchy-boot-secure enable --yes" not in calls, f"{c.name}: enrolled despite PK present: {calls}"
    assert "omarchy-system firmware" in calls
    print(f"PASS {c.name}")


def test_configured_wiped_keys_reenroll() -> None:
    # 3a. Configured + wiped keys + SetupMode=1 (even with pending reboot & passing boot chain!)
    c = Case("configured-wiped-setupmode")
    (c.root / "var/lib/omarchy/boot").mkdir(parents=True)
    (c.root / "var/lib/omarchy/boot/state").write_text("secure_boot=enabled\n")
    (c.root / "proc/sys/kernel/random").mkdir(parents=True)
    (c.root / "proc/sys/kernel/random/boot_id").write_text("boot-123\n")
    (c.root / "var/lib/omarchy/boot/.secure-boot-pending-reboot").write_text("boot-123\n")
    write_efivar(c.root, "SecureBoot", 0)
    write_efivar(c.root, "SetupMode", 1)
    res, calls = c.run(status_mode="sb-off", choose="Re-enroll Secure Boot keys", confirm_answers="yes,no")
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr} out={res.stdout}"
    assert "Keys are enrolled" not in res.stdout, f"{c.name}: falsely claimed keys are enrolled"
    assert "omarchy-boot-secure enable --yes" in calls, f"{c.name}: re-enroll did not run enable: {calls}"
    print(f"PASS {c.name}")

    # 3b. Configured + wiped keys + Audit Mode (SetupMode absent)
    c = Case("configured-wiped-audit-absent")
    (c.root / "var/lib/omarchy/boot").mkdir(parents=True)
    (c.root / "var/lib/omarchy/boot/state").write_text("secure_boot=enabled\n")
    write_efivar(c.root, "SecureBoot", 0)
    res, calls = c.run(status_mode="ca-enrolled", choose="Re-enroll Secure Boot keys", confirm_answers="yes,yes")
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert "Keys are enrolled" not in res.stdout, f"{c.name}: falsely claimed keys are enrolled"
    assert "omarchy-boot-secure enable --yes" in calls, f"{c.name}: did not enroll: {calls}"
    assert "omarchy-system reboot" in calls, f"{c.name}: expected normal reboot after Audit re-enroll: {calls}"
    print(f"PASS {c.name}")

    # 3c. Configured + wiped keys + Audit Mode (SetupMode=0, AuditMode=1)
    c = Case("configured-wiped-audit-flag")
    (c.root / "var/lib/omarchy/boot").mkdir(parents=True)
    (c.root / "var/lib/omarchy/boot/state").write_text("secure_boot=enabled\n")
    write_efivar(c.root, "SecureBoot", 0)
    write_efivar(c.root, "SetupMode", 0)
    write_efivar(c.root, "AuditMode", 1)
    res, calls = c.run(status_mode="wiped", choose="Re-enroll Secure Boot keys", confirm_answers="yes,yes")
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert "omarchy-boot-secure enable --yes" in calls
    assert "omarchy-system reboot" in calls
    print(f"PASS {c.name}")


def test_healthy_existing_flows() -> None:
    # 4a. CA enrolled + PK present + SetupMode absent + SecureBoot=0 -> re-enables, asks firmware reboot
    c = Case("ca-enrolled-pk-no-setupmode")
    write_efivar(c.root, "SecureBoot", 0)
    write_pk(c.root)
    res, calls = c.run(status_mode="ca-enrolled", confirm_answers="yes,yes")
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert "omarchy-boot-secure enable --yes" in calls, f"{c.name}: should re-enable with PK+CA: {calls}"
    assert "omarchy-system firmware" in calls, (
        f"{c.name}: without new PK enrollment and SecureBoot=0, expected firmware reboot: {calls}"
    )
    print(f"PASS {c.name}")

    # 4b. Standard SetupMode=1 enrollment -> normal reboot
    c = Case("setupmode-1-standard")
    write_efivar(c.root, "SecureBoot", 0)
    write_efivar(c.root, "SetupMode", 1)
    res, calls = c.run(confirm_answers="yes,yes")
    assert res.returncode == 0
    assert "omarchy-boot-secure enable --yes" in calls
    assert "omarchy-system reboot" in calls
    print(f"PASS {c.name}")

    # 4c. Existing sbctl keys with SetupMode=0 -> User Mode append enrollment
    c = Case("sbctl-keys-setupmode-0")
    write_efivar(c.root, "SecureBoot", 0)
    write_efivar(c.root, "SetupMode", 0)
    write_pk(c.root)
    write_sbctl_keys(c.root)
    res, calls = c.run(confirm_answers="yes,yes")
    assert res.returncode == 0
    assert "omarchy-boot-secure enable --yes" in calls
    assert "omarchy-system firmware" in calls
    print(f"PASS {c.name}")

    # 4d. Configured + active SecureBoot=1 + PK -> healthy active screen
    c = Case("configured-active")
    (c.root / "var/lib/omarchy/boot").mkdir(parents=True)
    (c.root / "var/lib/omarchy/boot/state").write_text("secure_boot=enabled\n")
    write_pk(c.root)
    write_efivar(c.root, "SecureBoot", 1)
    write_efivar(c.root, "SetupMode", 0)
    res, calls = c.run(status_mode="pass", choose="Done")
    assert res.returncode == 0
    assert "Secure Boot is active" in res.stdout
    print(f"PASS {c.name}")

    # 4e. Configured + SecureBoot=0 + PK + boot chain ready -> offers Reboot into UEFI settings
    c = Case("configured-enrolled-off")
    (c.root / "var/lib/omarchy/boot").mkdir(parents=True)
    (c.root / "var/lib/omarchy/boot/state").write_text("secure_boot=enabled\n")
    write_pk(c.root)
    write_efivar(c.root, "SecureBoot", 0)
    write_efivar(c.root, "SetupMode", 0)
    res, calls = c.run(status_mode="sb-off", choose="Reboot into UEFI settings")
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert "omarchy-system firmware" in calls
    print(f"PASS {c.name}")

    # 4f. Fatal status error propagates exit code
    c = Case("configured-status-error")
    (c.root / "var/lib/omarchy/boot").mkdir(parents=True)
    (c.root / "var/lib/omarchy/boot/state").write_text("secure_boot=enabled\n")
    write_pk(c.root)
    res, _ = c.run(status_mode="error")
    assert res.returncode == 2, f"{c.name}: expected rc=2, got {res.returncode}"
    print(f"PASS {c.name}")


def test_rl_state_machine_matrix() -> None:
    """Exhaustive RL truth-table sweep over UEFI enrollment states."""
    setup_vals = [None, 0, 1]
    audit_vals = [None, 0, 1]
    sb_vals = [0, 1]
    pk_vals = [False, True]
    ca_vals = [False, True]

    checked = 0
    for setup_mode, audit_mode, sb, has_pk, ca in itertools.product(
        setup_vals, audit_vals, sb_vals, pk_vals, ca_vals
    ):
        # Compute ground-truth UEFI state-machine expectations
        fw_writable = (
            (setup_mode is None or (setup_mode == 0 and audit_mode == 1))
            and sb == 0
            and not has_pk
        )
        can_enroll = False
        enrolled_new_pk = False
        if setup_mode == 1:
            can_enroll = True
            enrolled_new_pk = True
        elif fw_writable:
            can_enroll = True
            enrolled_new_pk = True
        elif (setup_mode == 0 or has_pk) and ca:
            can_enroll = True
            enrolled_new_pk = False

        c = Case(f"matrix-s{setup_mode}-a{audit_mode}-sb{sb}-pk{int(has_pk)}-ca{int(ca)}")
        write_efivar(c.root, "SecureBoot", sb)
        if setup_mode is not None:
            write_efivar(c.root, "SetupMode", setup_mode)
        if audit_mode is not None:
            write_efivar(c.root, "AuditMode", audit_mode)
        if has_pk:
            write_pk(c.root)

        res, calls = c.run(
            status_mode="ca-enrolled" if ca else "clean",
            confirm_answers="yes,yes",
        )
        assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"

        did_enroll = "omarchy-boot-secure enable --yes" in calls
        assert did_enroll == can_enroll, (
            f"{c.name}: expected enroll={can_enroll}, got {did_enroll} (calls={calls})"
        )
        if can_enroll:
            expected_reboot = "omarchy-system firmware" if (not enrolled_new_pk and sb == 0) else "omarchy-system reboot"
            assert expected_reboot in calls, f"{c.name}: expected {expected_reboot}, got {calls}"
        else:
            assert "omarchy-system firmware" in calls, f"{c.name}: expected firmware setup redirect, got {calls}"
        checked += 1

    print(f"PASS rl-state-machine-matrix ({checked} states verified)")


def main() -> None:
    assert Path(SCRIPT).is_file(), f"{SCRIPT} is missing"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    test_audit_mode_enrollment()
    test_audit_negative_guards()
    test_configured_wiped_keys_reenroll()
    test_healthy_existing_flows()
    test_rl_state_machine_matrix()
    print("all checks passed")


if __name__ == "__main__":
    main()
