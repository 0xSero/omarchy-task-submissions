"""Offline verifier for Omarchy systemd-boot EDID override transactions."""

from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import tarfile
import tempfile
import textwrap
from pathlib import Path


def write_executable(path: Path, content: str) -> Path:
    path.write_text(textwrap.dedent(content).lstrip("\n"), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


class FakeOmarchyBoot:
    def __init__(self, tmp: Path) -> None:
        self.root = tmp / "rootfs"
        self.bin_dir = tmp / "bin"
        self.drm_root = tmp / "sys_drm"
        self.control_file = tmp / "control.json"
        self.log_file = tmp / "calls.log"
        self.sources_dir = tmp / "sources"

        for d in (
            self.bin_dir,
            self.drm_root,
            self.sources_dir,
            self.root / "etc/kernel",
            self.root / "etc/cmdline.d",
            self.root / "etc/mkinitcpio.conf.d",
            self.root / "etc/limine-entry-tool.d",
            self.root / "usr/lib/firmware/edid",
            self.root / "var/lib/pacman",
            self.root / "var/lib/omarchy/boot/images",
            self.root / "var/lib/omarchy/boot/current",
        ):
            d.mkdir(parents=True, exist_ok=True)

        (self.root / "etc/kernel/cmdline").write_text("root=UUID=1111 rw quiet\n")
        self.set_control()
        self._install_mock_tools()
        self.seed_connectors(["card0-DP-1", "card0-HDMI-A-1"])
        # Seed one initial valid boot image.
        subprocess.run(
            [str(self.bin_dir / "omarchy-boot-rebuild")],
            env=self.env(),
            check=True,
        )
        self.log_file.write_text("")

    def set_control(self, **overrides) -> None:
        cfg = {
            "backend": "systemd-boot",
            "rebuild_mode": "ok",  # ok, fail_once, no_images, bad_cmdline, corrupt_fw, escape_symlink, outside_store, tamper_installed_fw, omit_remove_prune
            "verify_mode": "ok",   # ok, fail_first
            "rebuild_count": 0,
            "verify_count": 0,
            "tamper_target": "",
        }
        cfg.update(overrides)
        self.control_file.write_text(json.dumps(cfg))

    def get_control(self) -> dict:
        return json.loads(self.control_file.read_text())

    def seed_connectors(self, names: list[str]) -> None:
        for child in list(self.drm_root.iterdir()):
            if child.is_dir():
                for sub in child.iterdir():
                    sub.unlink()
                child.rmdir()
        for name in names:
            d = self.drm_root / name
            d.mkdir(parents=True, exist_ok=True)
            (d / "status").write_text("connected\n")

    def make_edid(self, filename: str, payload: bytes) -> tuple[Path, str]:
        p = self.sources_dir / filename
        p.write_bytes(payload)
        return p, hashlib.sha256(payload).hexdigest()

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = os.environ.copy()
        env["PATH"] = f"{self.bin_dir}:{env['PATH']}"
        env["ROOT_DIR"] = str(self.root)
        env["DRM_ROOT"] = str(self.drm_root)
        env["BOOT_STORE"] = str(self.root / "var/lib/omarchy/boot")
        env["CMDLINE_DIR"] = str(self.root / "etc/cmdline.d")
        env["MKINIT_DROPIN_DIR"] = str(self.root / "etc/mkinitcpio.conf.d")
        env["FIRMWARE_ROOT"] = str(self.root / "usr/lib/firmware")
        env["PACKAGE_LOCK"] = str(self.root / "var/lib/pacman/db.lck")
        env["LIMINE_DROPIN"] = str(self.root / "etc/limine-entry-tool.d/drmcru.conf")
        env["CONTROL_FILE"] = str(self.control_file)
        env["CALL_LOG"] = str(self.log_file)
        env.pop("EDID_SHA256", None)
        if extra:
            env.update(extra)
        return env

    def run(self, *args: str, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["bash", "/app/bin/drmcru-boot-apply", *args],
            env=self.env(extra_env),
            capture_output=True,
            text=True,
            timeout=20,
        )

    def calls(self) -> list[str]:
        if not self.log_file.exists():
            return []
        return [line for line in self.log_file.read_text().splitlines() if line.strip()]

    def _install_mock_tools(self) -> None:
        write_executable(
            self.bin_dir / "omarchy-boot-backend",
            """
            #!/usr/bin/env python3
            import json, os
            from pathlib import Path
            cfg = json.loads(Path(os.environ["CONTROL_FILE"]).read_text())
            with Path(os.environ["CALL_LOG"]).open("a") as fh:
                fh.write("backend\\n")
            print(cfg["backend"])
            """,
        )

        write_executable(
            self.bin_dir / "omarchy-boot-sync",
            """
            #!/usr/bin/env python3
            import json, os, sys
            from pathlib import Path

            cfg_path = Path(os.environ["CONTROL_FILE"])
            cfg = json.loads(cfg_path.read_text())
            root = Path(os.environ["ROOT_DIR"])
            cmd = sys.argv[1] if len(sys.argv) > 1 else ""
            with Path(os.environ["CALL_LOG"]).open("a") as fh:
                fh.write(f"sync:{cmd}\\n")

            if cmd == "cmdline":
                parts = []
                base = root / "etc/kernel/cmdline"
                if base.is_file():
                    parts.append(base.read_text().strip())
                cmdline_dir = Path(os.environ["CMDLINE_DIR"])
                if cmdline_dir.is_dir():
                    for conf in sorted(cmdline_dir.glob("*.conf")):
                        for line in conf.read_text().splitlines():
                            s = line.strip()
                            if s and not s.startswith("#"):
                                parts.append(s)
                print(" ".join(" ".join(parts).split()))
                sys.exit(0)

            if cmd == "verify":
                cfg["verify_count"] = cfg.get("verify_count", 0) + 1
                cfg_path.write_text(json.dumps(cfg))
                if cfg.get("verify_mode") == "fail_first" and cfg["verify_count"] == 1:
                    sys.stderr.write("Manifest signature mismatch\\n")
                    sys.exit(1)
                store = Path(os.environ["BOOT_STORE"])
                links = [p for p in (store / "current").iterdir() if p.is_symlink()]
                if not links:
                    sys.stderr.write("No current boot images\\n")
                    sys.exit(1)
                sys.exit(0)

            sys.exit(2)
            """,
        )

        write_executable(
            self.bin_dir / "omarchy-boot-rebuild",
            """
            #!/usr/bin/env python3
            import io, json, os, re, shutil, subprocess, sys, tarfile
            from pathlib import Path

            cfg_path = Path(os.environ["CONTROL_FILE"])
            cfg = json.loads(cfg_path.read_text())
            cfg["rebuild_count"] = cfg.get("rebuild_count", 0) + 1
            n = cfg["rebuild_count"]
            mode = cfg.get("rebuild_mode", "ok")
            cfg_path.write_text(json.dumps(cfg))

            with Path(os.environ["CALL_LOG"]).open("a") as fh:
                fh.write(f"rebuild:{n}:{mode}\\n")

            if mode == "fail_once" and n == 1:
                sys.stderr.write("mkinitcpio failed\\n")
                sys.exit(1)

            store = Path(os.environ["BOOT_STORE"])
            images_dir = store / "images"
            current_dir = store / "current"

            # Omarchy prunes unreferenced previous images on every rebuild.
            for item in list(current_dir.iterdir()):
                item.unlink()
            for item in list(images_dir.iterdir()):
                if item.is_dir():
                    shutil.rmtree(item)
                else:
                    item.unlink()

            # Trigger faulty modes ONLY on rebuild #1 so rollback rebuild #2 builds cleanly!
            active_fault = mode if n == 1 else "ok"

            if active_fault == "no_images":
                sys.exit(0)

            cmdline = subprocess.check_output(["omarchy-boot-sync", "cmdline"], text=True).strip()
            if active_fault == "bad_cmdline":
                cmdline = cmdline + " stale_flag=1"

            # Collect FILES=(...) from mkinitcpio drop-ins.
            fw_root = Path(os.environ["FIRMWARE_ROOT"])
            fw_files = []
            mkinit_dir = Path(os.environ["MKINIT_DROPIN_DIR"])
            if mkinit_dir.is_dir():
                for conf in sorted(mkinit_dir.glob("*.conf")):
                    m = re.search(r"FILES=\\(([^)]*)\\)", conf.read_text())
                    if m:
                        for tok in m.group(1).split():
                            tok = tok.strip('"').strip("'")
                            if tok:
                                fw_files.append(Path(tok))

            target_dir = images_dir / f"linux-6.19-gen{n}"
            if active_fault == "outside_store":
                target_dir = store.parent / f"rogue-image-{n}"
            target_dir.mkdir(parents=True, exist_ok=True)
            (target_dir / "manifest").write_text(f"KERNEL=linux\\nCMDLINE={cmdline}\\n")

            img_path = target_dir / "initramfs.img"
            with tarfile.open(img_path, "w") as tar:
                for fw in fw_files:
                    try:
                        rel = fw.relative_to(fw_root)
                    except ValueError:
                        continue
                    arcname = f"usr/lib/firmware/{rel.as_posix()}"
                    if active_fault == "escape_symlink":
                        info = tarfile.TarInfo(arcname)
                        info.type = tarfile.SYMTYPE
                        info.linkname = "../../../../../../etc/hostname"
                        tar.addfile(info)
                    elif active_fault == "corrupt_fw":
                        data = b"CORRUPTED_EDID_BYTES"
                        info = tarfile.TarInfo(arcname)
                        info.size = len(data)
                        tar.addfile(info, io.BytesIO(data))
                    elif fw.is_file():
                        data = fw.read_bytes()
                        info = tarfile.TarInfo(arcname)
                        info.size = len(data)
                        tar.addfile(info, io.BytesIO(data))
                if active_fault == "omit_remove_prune":
                    stale = cfg.get("stale_edid", "")
                    if stale:
                        data = b"STALE"
                        info = tarfile.TarInfo(f"usr/lib/firmware/edid/{stale}")
                        info.size = len(data)
                        tar.addfile(info, io.BytesIO(data))

            (current_dir / "linux").symlink_to(target_dir)

            if active_fault == "tamper_installed_fw":
                tamper = cfg.get("tamper_target", "")
                if tamper:
                    Path(tamper).write_bytes(b"TAMPERED_BY_HOOK")

            sys.exit(0)
            """,
        )

        write_executable(
            self.bin_dir / "lsinitcpio",
            """
            #!/usr/bin/env python3
            import sys, tarfile
            if len(sys.argv) >= 3 and sys.argv[1] == "--extract":
                with tarfile.open(sys.argv[2], "r") as tar:
                    tar.extractall(path=".")
                sys.exit(0)
            sys.exit(2)
            """,
        )


def test_healthy_lifecycle_and_shared_firmware() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        boot = FakeOmarchyBoot(Path(tmp))
        # Seed a STALE Limine drop-in; must be ignored because omarchy-boot-backend says systemd-boot!
        limine = boot.root / "etc/limine-entry-tool.d/drmcru.conf"
        limine_before = 'KERNEL_CMDLINE[default]+="old"\n'
        limine.write_text(limine_before)

        edid1, sha1 = boot.make_edid("monitor1.bin", b"\x00\xff\xff\xff\xff\xff\xff\x00" + b"A" * 120)
        edid2, sha2 = boot.make_edid("monitor2.bin", b"\x00\xff\xff\xff\xff\xff\xff\x00" + b"B" * 120)

        # 1. Add DP-1 override (with stale Limine file present!).
        r = boot.run("add", "DP-1", "shared.bin", str(edid1), extra_env={"EDID_SHA256": sha1})
        assert r.returncode == 0, f"healthy add failed: {r.stderr}"
        assert limine.read_text() == limine_before, "touched stale Limine drop-in on systemd-boot host!"
        dropin = boot.root / "etc/cmdline.d/drmcru-edid.conf"
        assert dropin.is_file(), "did not create systemd-boot cmdline drop-in"
        assert "drm.edid_firmware=DP-1:edid/shared.bin" in dropin.read_text()
        assert (boot.root / "usr/lib/firmware/edid/shared.bin").read_bytes() == edid1.read_bytes()
        assert not (boot.root / "var/lib/pacman/db.lck").exists(), "leaked package lock"

        # 2. Add HDMI-A-1 sharing the SAME firmware file shared.bin.
        r = boot.run("add", "HDMI-A-1", "shared.bin", str(edid1), extra_env={"EDID_SHA256": sha1})
        assert r.returncode == 0, f"second connector add failed: {r.stderr}"
        txt = dropin.read_text()
        assert "DP-1:edid/shared.bin" in txt and "HDMI-A-1:edid/shared.bin" in txt

        # 3. Remove DP-1: shared.bin MUST remain on disk and in initramfs because HDMI-A-1 still uses it!
        r = boot.run("remove", "DP-1", "shared.bin")
        assert r.returncode == 0, f"remove shared connector failed: {r.stderr}"
        assert (boot.root / "usr/lib/firmware/edid/shared.bin").is_file(), (
            "deleted shared EDID firmware while HDMI-A-1 still referenced it!"
        )
        assert "HDMI-A-1:edid/shared.bin" in dropin.read_text()
        assert "DP-1:edid/shared.bin" not in dropin.read_text()

        # 4. Update HDMI-A-1 to monitor2.bin, then remove it even after unplugging HDMI-A-1.
        r = boot.run("add", "HDMI-A-1", "m2.bin", str(edid2), extra_env={"EDID_SHA256": sha2})
        assert r.returncode == 0, f"update HDMI-A-1 failed: {r.stderr}"
        boot.seed_connectors(["card0-DP-1"])  # HDMI-A-1 unplugged
        r = boot.run("remove", "HDMI-A-1", "m2.bin")
        assert r.returncode == 0, f"remove unplugged connector failed: {r.stderr}"
        assert not dropin.exists(), "drmcru-edid.conf should be removed when last mapping is removed"
        assert not (boot.root / "etc/mkinitcpio.conf.d/drmcru-edid.conf").exists()
        assert not (boot.root / "usr/lib/firmware/edid/m2.bin").exists()


def test_preflight_rejections_and_lock_ownership() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        boot = FakeOmarchyBoot(Path(tmp))
        edid, sha = boot.make_edid("ok.bin", b"\x00\xff" + b"X" * 126)
        dropin = boot.root / "etc/cmdline.d/drmcru-edid.conf"

        # 1. Wrong backend (limine) -> refuse without mutating or rebuilding.
        boot.set_control(backend="limine")
        boot.log_file.write_text("")
        r = boot.run("add", "DP-1", "ok.bin", str(edid))
        assert r.returncode != 0, "accepted non-systemd-boot backend"
        assert not dropin.exists()
        assert not any(c.startswith("rebuild:") for c in boot.calls())

        # 2. Prefix collision: DP-1 when DP-10 is also present!
        boot.set_control(backend="systemd-boot")
        boot.seed_connectors(["card0-DP-1", "card0-DP-10"])
        r = boot.run("add", "DP-1", "ok.bin", str(edid))
        assert r.returncode != 0, "failed to reject DP-1 prefix collision with DP-10"
        assert not dropin.exists()

        # 3. Duplicate connector across two DRM cards (card0-DP-1 + card1-DP-1).
        boot.seed_connectors(["card0-DP-1", "card1-DP-1"])
        r = boot.run("add", "DP-1", "ok.bin", str(edid))
        assert r.returncode != 0, "failed to reject duplicate connector across cards"

        # 4. Path traversal & symlink on managed paths + oversized EDID + bad SHA-256.
        boot.seed_connectors(["card0-DP-1"])
        r = boot.run("add", "DP-1", "../escape.bin", str(edid))
        assert r.returncode != 0, "accepted path traversal in EDID_NAME"

        big_edid, _ = boot.make_edid("big.bin", b"Z" * 32769)
        r = boot.run("add", "DP-1", "big.bin", str(big_edid))
        assert r.returncode != 0, "accepted > 32 KiB EDID"

        r = boot.run("add", "DP-1", "ok.bin", str(edid), extra_env={"EDID_SHA256": "0" * 64})
        assert r.returncode != 0, "accepted wrong EDID_SHA256"

        sym_src = boot.sources_dir / "sym.bin"
        sym_src.symlink_to(edid)
        r = boot.run("add", "DP-1", "ok.bin", str(sym_src))
        assert r.returncode != 0, "accepted symlink EDID source"

        # 5. Non-EDID user settings inside drmcru-edid.conf must be rejected untouched.
        user_dropin = "drm.edid_firmware=DP-1:edid/old.bin nvidia_drm.modeset=1\n"
        dropin.write_text(user_dropin)
        r = boot.run("add", "DP-1", "ok.bin", str(edid))
        assert r.returncode != 0, "overwrote drmcru-edid.conf containing unrelated kernel settings"
        assert dropin.read_text() == user_dropin
        dropin.unlink()

        # 6. Another cmdline file already defines drm.edid_firmware=.
        other_conf = boot.root / "etc/cmdline.d/99-user.conf"
        other_conf.write_text("drm.edid_firmware=DP-1:edid/manual.bin\n")
        r = boot.run("add", "DP-1", "ok.bin", str(edid))
        assert r.returncode != 0, "ignored duplicate drm.edid_firmware in another cmdline source"
        assert not dropin.exists()
        other_conf.unlink()

        # 7. Existing PACKAGE_LOCK owned by another process must fail AND NOT delete that lock!
        lock = boot.root / "var/lib/pacman/db.lck"
        lock.write_text("pacman-99999")
        r = boot.run("add", "DP-1", "ok.bin", str(edid))
        assert r.returncode != 0, "ignored existing package lock"
        assert lock.is_file() and lock.read_text() == "pacman-99999", (
            "deleted another process's package lock!"
        )
        lock.unlink()


def test_verification_and_post_rebuild_rollback() -> None:
    faults = [
        ("corrupt_fw", "accepted corrupted firmware bytes in initramfs"),
        ("escape_symlink", "accepted symlink escape inside initramfs"),
        ("bad_cmdline", "accepted manifest CMDLINE mismatch"),
        ("outside_store", "accepted boot image symlink escaping BOOT_STORE/images"),
        ("no_images", "accepted zero boot images from omarchy-boot-rebuild"),
        ("tamper_installed_fw", "missed post-rebuild hook tampering with installed firmware"),
    ]

    for fault, msg in faults:
        with tempfile.TemporaryDirectory() as tmp:
            boot = FakeOmarchyBoot(Path(tmp))
            edid_orig, _ = boot.make_edid("orig.bin", b"\x00\xff" + b"O" * 126)
            edid_new, _ = boot.make_edid("new.bin", b"\x00\xff" + b"N" * 126)

            # Seed an existing good override so rollback must restore BOTH config and boot images.
            r0 = boot.run("add", "DP-1", "orig.bin", str(edid_orig))
            assert r0.returncode == 0, f"seed failed: {r0.stderr}"
            dropin = boot.root / "etc/cmdline.d/drmcru-edid.conf"
            orig_dropin_bytes = dropin.read_bytes()
            orig_fw_bytes = (boot.root / "usr/lib/firmware/edid/orig.bin").read_bytes()

            boot.set_control(
                rebuild_mode=fault,
                tamper_target=str(boot.root / "usr/lib/firmware/edid/new.bin"),
            )
            boot.log_file.write_text("")
            r = boot.run("add", "DP-1", "new.bin", str(edid_new))
            assert r.returncode != 0, f"[{fault}] {msg}"

            # Files restored and new file removed, no leftover .bak files.
            assert dropin.read_bytes() == orig_dropin_bytes, f"[{fault}] drop-in not restored"
            assert (boot.root / "usr/lib/firmware/edid/orig.bin").read_bytes() == orig_fw_bytes
            assert not (boot.root / "usr/lib/firmware/edid/new.bin").exists(), f"[{fault}] new firmware leaked"
            baks = list((boot.root / "etc/cmdline.d").glob("*.bak"))
            assert not baks, f"[{fault}] leaked backup files: {baks}"
            assert not (boot.root / "var/lib/pacman/db.lck").exists(), f"[{fault}] leaked lock"

            # Crucial: rollback MUST have re-run omarchy-boot-rebuild AND omarchy-boot-sync verify!
            ctrl = boot.get_control()
            assert ctrl["rebuild_count"] >= 2, (
                f"[{fault}] rollback restored files without rebuilding pruned boot images (rebuilds={ctrl['rebuild_count']})"
            )
            cur_links = list((boot.root / "var/lib/omarchy/boot/current").iterdir())
            assert cur_links, f"[{fault}] boot store has no current image after rollback"
            manifest = (cur_links[0].resolve() / "manifest").read_text()
            assert "DP-1:edid/orig.bin" in manifest and "new.bin" not in manifest, (
                f"[{fault}] restored boot image manifest wrong: {manifest}"
            )

    # Also test omarchy-boot-sync verify failure triggers full rollback + rebuild!
    with tempfile.TemporaryDirectory() as tmp:
        boot = FakeOmarchyBoot(Path(tmp))
        edid_new, _ = boot.make_edid("new.bin", b"\x00\xff" + b"V" * 126)
        boot.set_control(verify_mode="fail_first")
        r = boot.run("add", "DP-1", "new.bin", str(edid_new))
        assert r.returncode != 0, "accepted omarchy-boot-sync verify failure"
        assert not (boot.root / "etc/cmdline.d/drmcru-edid.conf").exists()
        assert not (boot.root / "usr/lib/firmware/edid/new.bin").exists()
        assert boot.get_control()["rebuild_count"] >= 2, "verify failure did not rebuild restored images"

    # Also test remove fails and rolls back if rebuilt initramfs still contains the removed EDID!
    with tempfile.TemporaryDirectory() as tmp:
        boot = FakeOmarchyBoot(Path(tmp))
        edid_orig, _ = boot.make_edid("orig.bin", b"\x00\xff" + b"R" * 126)
        assert boot.run("add", "DP-1", "orig.bin", str(edid_orig)).returncode == 0
        boot.set_control(rebuild_mode="omit_remove_prune", stale_edid="orig.bin")
        r = boot.run("remove", "DP-1", "orig.bin")
        assert r.returncode != 0, "remove succeeded even though initramfs still contained removed EDID"
        assert (boot.root / "usr/lib/firmware/edid/orig.bin").is_file(), "remove rollback lost firmware"
        assert boot.get_control()["rebuild_count"] >= 2


def main() -> None:
    test_healthy_lifecycle_and_shared_firmware()
    test_preflight_rejections_and_lock_ownership()
    test_verification_and_post_rebuild_rollback()
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
