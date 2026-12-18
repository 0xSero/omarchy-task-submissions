"""Separate, offline verifier for fingerprint lock-screen recovery (PR #7158)."""

import os
import pwd
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

APPLY_LOCK = "/app/omarchy/bin/omarchy-apply-lock"
SETUP_FP = "/app/omarchy/bin/omarchy-setup-security-fingerprint"
REMOVE_FP = "/app/omarchy/bin/omarchy-remove-security-fingerprint"
RESUME_SRC = Path("/app/omarchy/default/systemd/system-sleep/fprintd-resume")

PAM_LOCK_PW = Path("/etc/pam.d/omarchy-lock-password")
PAM_LOCK_FP = Path("/etc/pam.d/omarchy-lock-fingerprint")
PAM_SUDO = Path("/etc/pam.d/sudo")
PAM_POLKIT = Path("/etc/pam.d/polkit-1")
RESUME_DST = Path("/usr/lib/systemd/system-sleep/fprintd-resume")
DROPIN_DIR = Path("/etc/systemd/system/fprintd.service.d")
DROPIN_DST = DROPIN_DIR / "10-stop-timeout.conf"
FPRINTD_LIST = Path("/usr/bin/fprintd-list")

STATE_DIR = Path("/var/lib/omarchy-fp-test")
MODE_FILE = STATE_DIR / "mode"
AFTER_ENROLL_FILE = STATE_DIR / "after-enroll-mode"
CALLS_LOG = STATE_DIR / "calls.log"


def reset_system(mode: str = "empty", after_enroll: str | None = None) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    MODE_FILE.write_text(mode + "\n")
    if after_enroll is None:
        if AFTER_ENROLL_FILE.exists():
            AFTER_ENROLL_FILE.unlink()
    else:
        AFTER_ENROLL_FILE.write_text(after_enroll + "\n")
    CALLS_LOG.write_text("")
    os.chmod(FPRINTD_LIST, 0o755)

    for p in (PAM_LOCK_PW, PAM_LOCK_FP, PAM_POLKIT, RESUME_DST, DROPIN_DST):
        if p.exists() or p.is_symlink():
            p.unlink()
    if DROPIN_DIR.exists():
        shutil.rmtree(DROPIN_DIR)

    PAM_SUDO.write_text("#%PAM-1.0\nauth include system-auth\n")
    fp_user_dir = Path("/var/lib/fprint/demo")
    if fp_user_dir.exists():
        shutil.rmtree(fp_user_dir)


def calls() -> list[str]:
    return [line for line in CALLS_LOG.read_text().splitlines() if line.strip()]


def run(cmd: list[str], extra_env: dict | None = None) -> subprocess.CompletedProcess:
    demo = pwd.getpwnam("demo")
    env = {
        "HOME": "/home/demo",
        "USER": "demo",
        "SUDO_USER": "demo",
        "SUDO_UID": str(demo.pw_uid),
        "OMARCHY_PATH": "/app/omarchy",
        "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
    }
    if extra_env:
        env.update(extra_env)
    return subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15.0)


def test_apply_lock_no_fingers_removes_existing_and_reloads() -> None:
    reset_system(mode="empty")
    PAM_LOCK_FP.write_text("old-pam\n")
    RESUME_DST.write_text("old-hook\n")
    DROPIN_DIR.mkdir(parents=True, exist_ok=True)
    DROPIN_DST.write_text("[Service]\nTimeoutStopSec=3s\n")

    res = run([APPLY_LOCK])
    assert res.returncode == 0, f"apply-lock empty rc={res.returncode}: {res.stderr}"
    assert PAM_LOCK_PW.is_file(), "password lock PAM must still be written"
    assert not PAM_LOCK_FP.exists(), "'has no fingers enrolled' was mistaken for an enrolled print!"
    assert not RESUME_DST.exists(), "resume hook was not removed when no fingers enrolled"
    assert not DROPIN_DST.exists(), "stop-timeout drop-in was not removed when no fingers enrolled"
    assert not DROPIN_DIR.exists(), "empty fprintd.service.d directory was not cleaned up"
    assert "systemctl daemon-reload" in calls(), f"expected daemon-reload after removing drop-in: {calls()}"
    print("PASS apply-lock-no-fingers-removes-existing")


def test_apply_lock_chroot_no_reload_when_already_clean() -> None:
    reset_system(mode="empty")
    res = run([APPLY_LOCK])
    assert res.returncode == 0, f"apply-lock clean rc={res.returncode}: {res.stderr}"
    assert not PAM_LOCK_FP.exists()
    assert not RESUME_DST.exists()
    assert not DROPIN_DST.exists()
    assert "systemctl daemon-reload" not in calls(), (
        f"must not call systemctl daemon-reload when drop-in did not exist (chroot safe): {calls()}"
    )

    # Also when /usr/bin/fprintd-list is not executable
    reset_system(mode="enrolled")
    try:
        os.chmod(FPRINTD_LIST, 0o644)
        res2 = run([APPLY_LOCK])
        assert res2.returncode == 0
        assert not PAM_LOCK_FP.exists()
        assert "systemctl daemon-reload" not in calls()
    finally:
        os.chmod(FPRINTD_LIST, 0o755)
    print("PASS apply-lock-chroot-no-reload")


def test_apply_lock_enrolled_installs_pam_and_recovery() -> None:
    reset_system(mode="enrolled")
    res = run([APPLY_LOCK])
    assert res.returncode == 0, f"apply-lock enrolled rc={res.returncode}: {res.stderr}"
    assert PAM_LOCK_PW.is_file()
    assert PAM_LOCK_FP.is_file() and "pam_fprintd.so" in PAM_LOCK_FP.read_text()
    assert RESUME_DST.is_file(), "resume hook was not installed"
    assert os.stat(RESUME_DST).st_mode & stat.S_IXUSR, "resume hook is not executable"
    assert DROPIN_DST.is_file() and "TimeoutStopSec=3s" in DROPIN_DST.read_text(), (
        "stop-timeout drop-in missing or wrong content"
    )
    assert "systemctl daemon-reload" in calls(), f"expected daemon-reload on install: {calls()}"
    print("PASS apply-lock-enrolled-installs-recovery")


def test_apply_lock_failed_probe_preserves_existing() -> None:
    for mode in ("error", "empty-output"):
        reset_system(mode=mode)
        PAM_LOCK_FP.write_text("#existing-fp-pam\n")
        RESUME_DST.write_text("#existing-resume-hook\n")
        DROPIN_DIR.mkdir(parents=True, exist_ok=True)
        DROPIN_DST.write_text("#existing-dropin\n")

        res = run([APPLY_LOCK])
        assert res.returncode == 0, f"apply-lock {mode} rc={res.returncode}: {res.stderr}"
        assert PAM_LOCK_FP.read_text() == "#existing-fp-pam\n", (
            f"failed probe ({mode}) wiped existing lock fingerprint PAM!"
        )
        assert RESUME_DST.read_text() == "#existing-resume-hook\n", (
            f"failed probe ({mode}) wiped existing resume hook!"
        )
        assert DROPIN_DST.read_text() == "#existing-dropin\n", (
            f"failed probe ({mode}) wiped existing stop-timeout drop-in!"
        )

        # Also when nothing existed before: unknown probe must NOT fabricate PAM
        reset_system(mode=mode)
        res2 = run([APPLY_LOCK])
        assert res2.returncode == 0
        assert not PAM_LOCK_FP.exists(), f"unknown probe ({mode}) falsely created fingerprint PAM"
    print("PASS apply-lock-failed-probe-preserves")


def test_apply_lock_pins_usr_bin_fprintd_list() -> None:
    reset_system(mode="empty")
    with tempfile.TemporaryDirectory() as evil_dir:
        evil = Path(evil_dir) / "fprintd-list"
        evil.write_text("#!/bin/bash\necho ' - #0: right-index-finger'\n")
        os.chmod(evil, 0o755)
        res = run([APPLY_LOCK], extra_env={"PATH": f"{evil_dir}:/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin"})
        assert res.returncode == 0
        assert not PAM_LOCK_FP.exists(), "omarchy-apply-lock trusted PATH fprintd-list instead of /usr/bin/fprintd-list!"
    print("PASS apply-lock-pins-usr-bin")


def test_resume_hook_post_nonblocking() -> None:
    reset_system(mode="enrolled")
    res = run([APPLY_LOCK])
    assert res.returncode == 0
    assert RESUME_DST.is_file()

    # pre phase must be a no-op
    CALLS_LOG.write_text("")
    r_pre = run([str(RESUME_DST), "pre", "suspend"])
    assert r_pre.returncode == 0
    assert calls() == [], f"resume hook must not call systemctl on 'pre': {calls()}"

    # post phase must enqueue non-blocking try-restart of fprintd.service
    CALLS_LOG.write_text("")
    r_post = run([str(RESUME_DST), "post", "suspend"])
    assert r_post.returncode == 0
    post_calls = calls()
    assert len(post_calls) == 1, f"expected 1 systemctl call on 'post', got {post_calls}"
    tokens = post_calls[0].split()
    assert tokens[0] == "systemctl"
    assert "--no-block" in tokens, f"resume hook must use --no-block to avoid resume deadlock: {post_calls}"
    assert "try-restart" in tokens, f"resume hook must use try-restart: {post_calls}"
    assert "fprintd.service" in tokens or "fprintd" in tokens, f"wrong unit in {post_calls}"
    print("PASS resume-hook-post-nonblocking")


def test_setup_delegates_and_checks_confirmation() -> None:
    # 1. Successful enrollment + probe confirms enrolled -> installs PAM + recovery
    reset_system(mode="empty", after_enroll="enrolled")
    res = run([SETUP_FP])
    assert res.returncode == 0, f"setup rc={res.returncode}: {res.stderr}"
    sudo_pam = PAM_SUDO.read_text()
    assert "omarchy-hw-laptop-closed" in sudo_pam and "pam_fprintd.so" in sudo_pam
    assert sudo_pam.index("omarchy-hw-laptop-closed") < sudo_pam.index("pam_fprintd.so")
    assert PAM_POLKIT.is_file() and "pam_fprintd.so" in PAM_POLKIT.read_text()
    assert PAM_LOCK_FP.is_file() and "pam_fprintd.so" in PAM_LOCK_FP.read_text()
    assert RESUME_DST.is_file(), "setup did not install resume hook via omarchy-apply-lock"
    assert DROPIN_DST.is_file(), "setup did not install stop-timeout drop-in via omarchy-apply-lock"
    print("PASS setup-installs-pam-and-recovery")

    # 2. Enrollment succeeds, but fprintd-list fails/returns empty so lock PAM is NOT created -> MUST exit non-zero
    for post_mode in ("error", "empty"):
        reset_system(mode="empty", after_enroll=post_mode)
        res2 = run([SETUP_FP])
        assert res2.returncode != 0, (
            f"setup reported success (rc=0) even though lock PAM was not confirmed (mode={post_mode})!"
        )
        assert not PAM_LOCK_FP.exists(), f"setup bypassed omarchy-apply-lock and wrote lock PAM directly ({post_mode})"
    print("PASS setup-fails-when-lock-unconfirmed")


def test_remove_cleans_pam_and_recovery() -> None:
    reset_system(mode="empty", after_enroll="enrolled")
    res = run([SETUP_FP])
    assert res.returncode == 0
    fp_user_dir = Path("/var/lib/fprint/demo")
    fp_user_dir.mkdir(parents=True, exist_ok=True)
    (fp_user_dir / "print").write_text("enrolled-data\n")

    CALLS_LOG.write_text("")
    res_rm = run([REMOVE_FP])
    assert res_rm.returncode == 0, f"remove rc={res_rm.returncode}: {res_rm.stderr}"
    assert "pam_fprintd.so" not in PAM_SUDO.read_text()
    assert "omarchy-hw-laptop-closed" not in PAM_SUDO.read_text()
    assert "pam_fprintd.so" not in PAM_POLKIT.read_text()
    assert not PAM_LOCK_FP.exists()
    assert not RESUME_DST.exists(), "remove left /usr/lib/systemd/system-sleep/fprintd-resume behind"
    assert not DROPIN_DST.exists(), "remove left 10-stop-timeout.conf behind"
    assert not DROPIN_DIR.exists(), "remove left empty fprintd.service.d behind"
    assert not fp_user_dir.exists(), "remove did not delete /var/lib/fprint/demo"
    assert "systemctl daemon-reload" in calls(), f"expected daemon-reload on remove: {calls()}"
    assert any(c.startswith("omarchy-pkg-drop ") for c in calls())

    # Second remove when already clean must not call daemon-reload
    CALLS_LOG.write_text("")
    res_rm2 = run([REMOVE_FP])
    assert res_rm2.returncode == 0
    assert "systemctl daemon-reload" not in calls(), (
        f"second remove called daemon-reload even though drop-in was absent: {calls()}"
    )
    print("PASS remove-cleans-pam-and-recovery")


def main() -> None:
    for path in (APPLY_LOCK, SETUP_FP, REMOVE_FP, str(RESUME_SRC)):
        assert Path(path).is_file(), f"Missing artifact {path}"

    test_apply_lock_no_fingers_removes_existing_and_reloads()
    test_apply_lock_chroot_no_reload_when_already_clean()
    test_apply_lock_enrolled_installs_pam_and_recovery()
    test_apply_lock_failed_probe_preserves_existing()
    test_apply_lock_pins_usr_bin_fprintd_list()
    test_resume_hook_post_nonblocking()
    test_setup_delegates_and_checks_confirmation()
    test_remove_cleans_pam_and_recovery()
    print("all checks passed")


if __name__ == "__main__":
    main()
