"""Adversarial verifier for gpu-memory-cap-cleanup (omarchy-apply-gpu-memory + omarchy-boot-cmdline)."""
import os
import subprocess
import tempfile
from pathlib import Path

BIN_DIR = Path("/app/bin")
APPLY = str(BIN_DIR / "omarchy-apply-gpu-memory")
CMDLINE = str(BIN_DIR / "omarchy-boot-cmdline")

PAGE_SIZE = int(subprocess.check_output(["getconf", "PAGESIZE"]).decode().strip())
PAGE_KIB = PAGE_SIZE // 1024
RESERVE_KIB = 8 * 1024 * 1024


def expected_pages(total_kib: int) -> int:
    return (total_kib - RESERVE_KIB) // PAGE_KIB


class HostEnv:
    def __init__(self, tmp: Path, mem_kib: int, backends: str = "limine"):
        self.root = tmp
        self.pci = tmp / "pci"
        self.drivers = tmp / "drivers"
        self.limine = tmp / "limine-entry-tool.d"
        self.cmdline_d = tmp / "cmdline.d"
        self.meminfo = tmp / "meminfo"
        self.backends = backends

        for d in (self.pci, self.drivers, self.limine, self.cmdline_d):
            d.mkdir(parents=True, exist_ok=True)
        self.set_mem(mem_kib)

        # Unrelated bootloader drop-ins that MUST stay byte-for-byte untouched
        self.limine_other = self.limine / "cryptroot.conf"
        self.limine_other_bytes = b'KERNEL_CMDLINE[default]+=" cryptdevice=UUID=1111:root root=/dev/mapper/root"\n'
        self.limine_other.write_bytes(self.limine_other_bytes)

        self.sd_other = self.cmdline_d / "nvidia.conf"
        self.sd_other_bytes = b"nvidia_drm.modeset=1\n"
        self.sd_other.write_bytes(self.sd_other_bytes)

    def set_mem(self, mem_kib: int):
        self.meminfo.write_text(f"MemTotal:       {mem_kib} kB\nMemFree:        1024000 kB\n")

    def add_pci(self, addr: str, cls: str, vendor: str, driver: str | None = None, hwmon_in1: str | None = None):
        dev = self.pci / addr
        dev.mkdir(parents=True, exist_ok=True)
        (dev / "class").write_text(cls + "\n")
        (dev / "vendor").write_text(vendor + "\n")
        if driver is not None:
            drv_dir = self.drivers / driver
            drv_dir.mkdir(parents=True, exist_ok=True)
            link = dev / "driver"
            if link.is_symlink() or link.exists():
                link.unlink()
            link.symlink_to(drv_dir)
        if hwmon_in1 is not None:
            hm = dev / "hwmon" / "hwmon0"
            hm.mkdir(parents=True, exist_ok=True)
            (hm / "in1_label").write_text(hwmon_in1 + "\n")

    def seed_limine(self, params: str):
        (self.limine / "amd-gpu-memory.conf").write_text(f'KERNEL_CMDLINE[default]+=" {params}"\n')

    def seed_sd(self, params: str):
        (self.cmdline_d / "amd-gpu-memory.conf").write_text(f"{params}\n")

    def env_dict(self, use_conf_seam: bool = True) -> dict[str, str]:
        e = os.environ.copy()
        e["PATH"] = f"{BIN_DIR}:{e.get('PATH', '')}"
        e["OMARCHY_PCI_DEVICES_PATH"] = str(self.pci)
        e["OMARCHY_MEMINFO"] = str(self.meminfo)
        e["OMARCHY_BOOT_CMDLINE_DIR"] = str(self.cmdline_d)
        e["OMARCHY_BOOT_BACKENDS"] = self.backends
        if use_conf_seam:
            e["OMARCHY_AMD_GPU_MEMORY_CONF"] = str(self.limine / "amd-gpu-memory.conf")
            e.pop("OMARCHY_BOOT_LIMINE_DROPINS", None)
        else:
            e.pop("OMARCHY_AMD_GPU_MEMORY_CONF", None)
            e["OMARCHY_BOOT_LIMINE_DROPINS"] = str(self.limine)
        return e

    def run_apply(self, use_conf_seam: bool = True) -> subprocess.CompletedProcess:
        r = subprocess.run([APPLY], env=self.env_dict(use_conf_seam), capture_output=True, text=True)
        assert r.returncode == 0, f"omarchy-apply-gpu-memory failed ({r.returncode}): {r.stderr}"
        assert self.limine_other.read_bytes() == self.limine_other_bytes, "Unrelated limine drop-in was modified!"
        assert self.sd_other.read_bytes() == self.sd_other_bytes, "Unrelated systemd-boot drop-in was modified!"
        return r

    def limine_conf(self) -> Path:
        return self.limine / "amd-gpu-memory.conf"

    def sd_conf(self) -> Path:
        return self.cmdline_d / "amd-gpu-memory.conf"


def parse_limine_param(path: Path) -> str:
    text = path.read_text().strip()
    prefix = 'KERNEL_CMDLINE[default]+="'
    assert text.startswith(prefix) and text.endswith('"'), f"Bad limine format: {text!r}"
    return text[len(prefix):-1].strip()


def test_1_hybrid_amd_apu_plus_nvidia_cleans_both_backends():
    """Real yurei bug: Ryzen AM5 APU + discrete RTX 5090 must NOT set cap and MUST clean stale drop-ins."""
    with tempfile.TemporaryDirectory() as td:
        h = HostEnv(Path(td), mem_kib=63400000, backends="limine systemd-boot")
        h.add_pci("0000:01:00.0", "0x030000", "0x10de", driver="nvidia")
        h.add_pci("0000:79:00.0", "0x030000", "0x1002", driver="amdgpu", hwmon_in1="vddnb")
        h.seed_limine("ttm.pages_limit=13750539")
        h.seed_sd("ttm.pages_limit=13750539")
        h.run_apply()
        assert not h.limine_conf().exists(), "Stale limine amd-gpu-memory.conf survived on hybrid AMD+NVIDIA desktop"
        assert not h.sd_conf().exists(), "Stale systemd-boot amd-gpu-memory.conf survived on hybrid AMD+NVIDIA desktop"


def test_2_discrete_intel_arc_and_discrete_amd_added_later():
    """Adding discrete Intel Arc (non-00:02.0) or discrete AMD (no vddnb) must remove stale drop-in."""
    for label, addr, vendor, drv in [
        ("discrete_intel_arc", "0000:03:00.0", "0x8086", "xe"),
        ("discrete_amd_r9700", "0000:03:00.0", "0x1002", "amdgpu"),
        ("other_discrete_gpu", "0000:05:00.0", "0x1234", "customgpu"),
    ]:
        with tempfile.TemporaryDirectory() as td:
            h = HostEnv(Path(td), mem_kib=64 * 1024 * 1024, backends="limine")
            h.add_pci("0000:79:00.0", "0x030000", "0x1002", driver="amdgpu", hwmon_in1="vddnb")
            h.add_pci(addr, "0x030000", vendor, driver=drv)
            h.seed_limine("ttm.pages_limit=14680064")
            h.run_apply()
            assert not h.limine_conf().exists(), f"{label}: stale drop-in was not removed!"


def test_3_non_display_nvidia_audio_usb_does_not_disqualify_apu():
    """Catches naive vendor==0x10de check that ignores class 0x03*: non-display PCI functions are harmless."""
    with tempfile.TemporaryDirectory() as td:
        mem_kib = 64 * 1024 * 1024
        h = HostEnv(Path(td), mem_kib=mem_kib, backends="limine")
        h.add_pci("0000:c5:00.0", "0x030000", "0x1002", driver="amdgpu", hwmon_in1="vddnb")
        h.add_pci("0000:01:00.1", "0x040300", "0x10de", driver="snd_hda_intel")
        h.add_pci("0000:01:00.2", "0x0c0330", "0x10de", driver="xhci_hcd")
        h.add_pci("0000:00:1f.6", "0x020000", "0x8086", driver="e1000e")
        h.run_apply()
        assert h.limine_conf().exists(), "APU was falsely disqualified by non-display PCI functions"
        assert parse_limine_param(h.limine_conf()) == f"ttm.pages_limit={expected_pages(mem_kib)}"


def test_4_intel_igpu_xe_vs_i915_vs_unbound():
    """Intel 0000:00:02.0 on xe sets cap; switching to i915 or unbound cleans up without crashing."""
    with tempfile.TemporaryDirectory() as td:
        mem_kib = 48 * 1024 * 1024
        h = HostEnv(Path(td), mem_kib=mem_kib, backends="systemd-boot")
        h.add_pci("0000:00:02.0", "0x030000", "0x8086", driver="xe")
        h.run_apply(use_conf_seam=False)
        assert h.sd_conf().exists(), "Intel xe iGPU should set systemd-boot drop-in"
        assert h.sd_conf().read_text().strip() == f"ttm.pages_limit={expected_pages(mem_kib)}"
        assert not h.limine_conf().exists(), "Should not write limine drop-in when only systemd-boot is managed"

        # Switch to i915 -> must remove stale drop-in
        h.add_pci("0000:00:02.0", "0x030000", "0x8086", driver="i915")
        h.run_apply(use_conf_seam=False)
        assert not h.sd_conf().exists(), "Switching Intel iGPU to i915 must remove stale drop-in"

        # Seed again, then unbind driver (no driver symlink) -> must not crash and must remove stale drop-in
        h.seed_sd(f"ttm.pages_limit={expected_pages(mem_kib)}")
        (h.pci / "0000:00:02.0" / "driver").unlink()
        h.run_apply(use_conf_seam=False)
        assert not h.sd_conf().exists(), "Unbound Intel 00:02.0 must remove stale drop-in cleanly"


def test_5_ram_lifecycle_across_varied_sizes():
    """RL-style sweep across RAM sizes: upgrade recalculates, <=16 GiB cleans up stale drop-in."""
    with tempfile.TemporaryDirectory() as td:
        h = HostEnv(Path(td), mem_kib=24 * 1024 * 1024, backends="limine")
        h.add_pci("0000:c5:00.0", "0x030000", "0x1002", driver="amdgpu", hwmon_in1="vddnb")
        for gib in (24, 32, 64, 96, 128, 32):
            mem_kib = gib * 1024 * 1024
            h.set_mem(mem_kib)
            h.run_apply()
            assert h.limine_conf().exists(), f"Missing drop-in at {gib} GiB"
            got = parse_limine_param(h.limine_conf())
            want = f"ttm.pages_limit={expected_pages(mem_kib)}"
            assert got == want, f"At {gib} GiB expected {want}, got {got}"

        # Downgrade to exactly 16 GiB (pages == half RAM) -> must remove stale drop-in
        for small_gib in (16, 12, 8):
            h.seed_limine("ttm.pages_limit=14680064")
            h.set_mem(small_gib * 1024 * 1024)
            h.run_apply()
            assert not h.limine_conf().exists(), f"At {small_gib} GiB stale drop-in must be removed"


def test_6_dual_backend_desync_repair_and_idempotency():
    """Catches omarchy-boot-cmdline get only inspecting systemd-boot when limine is stale or missing."""
    mem_kib = 64 * 1024 * 1024
    want = f"ttm.pages_limit={expected_pages(mem_kib)}"
    stale = "ttm.pages_limit=6291456"

    # Case A: systemd-boot up-to-date, limine stale
    with tempfile.TemporaryDirectory() as td:
        h = HostEnv(Path(td), mem_kib=mem_kib, backends="limine systemd-boot")
        h.add_pci("0000:c5:00.0", "0x030000", "0x1002", driver="amdgpu", hwmon_in1="vddnb")
        h.seed_sd(want)
        h.seed_limine(stale)
        h.run_apply()
        assert parse_limine_param(h.limine_conf()) == want, "Failed to repair stale limine drop-in when systemd-boot matched"
        assert h.sd_conf().read_text().strip() == want

        # Case D: Idempotency once both match (second run should not rewrite files)
        m_lim = h.limine_conf().stat().st_mtime_ns
        m_sd = h.sd_conf().stat().st_mtime_ns
        out = h.run_apply().stdout.lower()
        assert "already" in out, f"Expected idempotent 'already' message, got: {out!r}"
        assert h.limine_conf().stat().st_mtime_ns == m_lim, "Limine drop-in rewritten unnecessarily when already synced"
        assert h.sd_conf().stat().st_mtime_ns == m_sd, "systemd-boot drop-in rewritten unnecessarily when already synced"

    # Case B: systemd-boot up-to-date, limine missing
    with tempfile.TemporaryDirectory() as td:
        h = HostEnv(Path(td), mem_kib=mem_kib, backends="limine systemd-boot")
        h.add_pci("0000:c5:00.0", "0x030000", "0x1002", driver="amdgpu", hwmon_in1="vddnb")
        h.seed_sd(want)
        h.run_apply()
        assert h.limine_conf().exists() and parse_limine_param(h.limine_conf()) == want, "Failed to recreate missing limine drop-in"

    # Case C: limine up-to-date, systemd-boot stale
    with tempfile.TemporaryDirectory() as td:
        h = HostEnv(Path(td), mem_kib=mem_kib, backends="limine systemd-boot")
        h.add_pci("0000:c5:00.0", "0x030000", "0x1002", driver="amdgpu", hwmon_in1="vddnb")
        h.seed_limine(want)
        h.seed_sd(stale)
        h.run_apply()
        assert h.sd_conf().read_text().strip() == want, "Failed to repair stale systemd-boot drop-in"


def test_7_none_backend_defaults_to_limine_and_standalone_cmdline_contract():
    """Verify 'none' fallback + standalone omarchy-boot-cmdline set/get/unset & input validation."""
    with tempfile.TemporaryDirectory() as td:
        mem_kib = 32 * 1024 * 1024
        h = HostEnv(Path(td), mem_kib=mem_kib, backends="none")
        h.add_pci("0000:c5:00.0", "0x030000", "0x1002", driver="amdgpu", hwmon_in1="vddnb")
        h.run_apply()
        want = f"ttm.pages_limit={expected_pages(mem_kib)}"
        assert parse_limine_param(h.limine_conf()) == want

        # Standalone omarchy-boot-cmdline checks
        env = h.env_dict(use_conf_seam=False)
        env["OMARCHY_BOOT_BACKENDS"] = "limine systemd-boot"
        subprocess.run([CMDLINE, "set", "custom-grp", "foo=1", "bar=2"], env=env, check=True)
        got = subprocess.check_output([CMDLINE, "get", "custom-grp"], env=env, text=True).strip()
        assert got == "foo=1 bar=2", f"Expected 'foo=1 bar=2', got {got!r}"

        # Comment line in systemd-boot drop-in still parsed cleanly
        (h.cmdline_d / "custom-grp.conf").write_text("# comment\nfoo=1   bar=2\n")
        got2 = subprocess.check_output([CMDLINE, "get", "custom-grp"], env=env, text=True).strip()
        assert got2 == "foo=1 bar=2", f"Comment/whitespace parsing broke: {got2!r}"

        # Invalid group name & quote rejection must still exit 2
        r_bad = subprocess.run([CMDLINE, "set", "../escape", "x=1"], env=env, capture_output=True)
        assert r_bad.returncode == 2, "Must reject invalid group name"
        r_q = subprocess.run([CMDLINE, "set", "ok-name", 'bad="quote"'], env=env, capture_output=True)
        assert r_q.returncode == 2, "Must reject quotes in params"

        subprocess.run([CMDLINE, "unset", "custom-grp"], env=env, check=True)
        assert not (h.limine / "custom-grp.conf").exists()
        assert not (h.cmdline_d / "custom-grp.conf").exists()


def test_8_clean_noop_when_absent_on_ineligible_host():
    """Ineligible host with no drop-in exits 0 and creates no files."""
    with tempfile.TemporaryDirectory() as td:
        h = HostEnv(Path(td), mem_kib=64 * 1024 * 1024, backends="limine systemd-boot")
        h.add_pci("0000:01:00.0", "0x030000", "0x10de", driver="nvidia")
        h.run_apply()
        assert not h.limine_conf().exists()
        assert not h.sd_conf().exists()


if __name__ == "__main__":
    test_1_hybrid_amd_apu_plus_nvidia_cleans_both_backends()
    test_2_discrete_intel_arc_and_discrete_amd_added_later()
    test_3_non_display_nvidia_audio_usb_does_not_disqualify_apu()
    test_4_intel_igpu_xe_vs_i915_vs_unbound()
    test_5_ram_lifecycle_across_varied_sizes()
    test_6_dual_backend_desync_repair_and_idempotency()
    test_7_none_backend_defaults_to_limine_and_standalone_cmdline_contract()
    test_8_clean_noop_when_absent_on_ineligible_host()
    print("ALL 8 ADVERSARIAL VERIFIER SUITES PASSED")
