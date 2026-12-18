"""Separate, offline verifier for Intel VAAPI PCI driver selection (PR #8514)."""

import random
import shutil
import subprocess
from pathlib import Path

HELPER = "/app/omarchy/bin/omarchy-hw-intel-vaapi-driver"
INSTALL_SCRIPT = "/app/omarchy/install/hardware/intel/video-acceleration.sh"
WORK = Path("/logs/verifier/cases")


def write_pci(dev_dir: Path, specs: list[tuple[str, str, str]]) -> None:
    if dev_dir.exists():
        shutil.rmtree(dev_dir)
    dev_dir.mkdir(parents=True)
    for idx, (vendor, devid, cls) in enumerate(specs):
        slot = dev_dir / f"0000:{idx:02x}:00.0"
        slot.mkdir()
        (slot / "vendor").write_text(vendor + "\n")
        (slot / "device").write_text(devid + "\n")
        (slot / "class").write_text(cls + "\n")


def run_helper(dev_dir: Path, lspci_log: Path) -> subprocess.CompletedProcess:
    env = {
        "OMARCHY_PCI_DEVICES_PATH": str(dev_dir),
        "VAAPI_LSPCI_LOG": str(lspci_log),
        "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
    }
    return subprocess.run(
        [HELPER], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10.0
    )


def run_install(dev_dir: Path, queue_file: Path, lspci_log: Path) -> subprocess.CompletedProcess:
    queue_file.write_text("")
    env = {
        "OMARCHY_PCI_DEVICES_PATH": str(dev_dir),
        "OMARCHY_PKG_QUEUE_FILE": str(queue_file),
        "VAAPI_LSPCI_LOG": str(lspci_log),
        "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
    }
    return subprocess.run(
        ["/bin/bash", "-euo", "pipefail", "-c", f'source "{INSTALL_SCRIPT}"'],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=10.0,
    )


def check_case(name: str, specs: list[tuple[str, str, str]], expected_drivers: set[str]) -> None:
    cdir = WORK / name
    dev_dir = cdir / "pci"
    lspci_log = cdir / "lspci.log"
    queue_file = cdir / "queue.txt"
    cdir.mkdir(parents=True, exist_ok=True)
    lspci_log.write_text("")
    write_pci(dev_dir, specs)

    res = run_helper(dev_dir, lspci_log)
    lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    assert lspci_log.read_text() == "", f"{name}: helper invoked lspci!"

    if not expected_drivers:
        assert res.returncode == 1 and lines == [], (
            f"{name}: expected rc=1 and empty output, got rc={res.returncode} out={lines!r}"
        )
    else:
        assert res.returncode == 0, f"{name}: expected rc=0, got rc={res.returncode} stderr={res.stderr}"
        assert len(lines) == len(set(lines)), f"{name}: duplicate driver lines: {lines}"
        assert set(lines) == expected_drivers, f"{name}: expected {expected_drivers}, got {set(lines)}"

    ires = run_install(dev_dir, queue_file, lspci_log)
    assert ires.returncode == 0, f"{name}: video-acceleration.sh failed rc={ires.returncode}: {ires.stderr}"
    assert lspci_log.read_text() == "", f"{name}: video-acceleration.sh invoked lspci!"

    queued = [line.strip() for line in queue_file.read_text().splitlines() if line.strip()]
    expected_pkgs: set[str] = set()
    if "intel-media-driver" in expected_drivers:
        expected_pkgs |= {"intel-media-driver", "libvpl", "vpl-gpu-rt"}
    if "libva-intel-driver" in expected_drivers:
        expected_pkgs.add("libva-intel-driver")
    assert set(queued) == expected_pkgs, f"{name}: expected queued {expected_pkgs}, got {queued}"


def main() -> None:
    for p in (HELPER, INSTALL_SCRIPT):
        assert Path(p).is_file(), f"Missing {p}"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    # Single-GPU classification table (including non-monotonic & boundary traps)
    single_cases = [
        # i965 (libva-intel-driver)
        ("gm45", "0x2a42", {"libva-intel-driver"}),
        ("g45-4series", "0x2e22", {"libva-intel-driver"}),
        ("ironlake", "0x0046", {"libva-intel-driver"}),
        ("sandy-bridge", "0x0126", {"libva-intel-driver"}),
        ("ivy-bridge", "0x0166", {"libva-intel-driver"}),
        ("bay-trail-0f31", "0x0f31", {"libva-intel-driver"}),
        ("bay-trail-0f33", "0x0f33", {"libva-intel-driver"}),
        ("haswell-0416", "0x0416", {"libva-intel-driver"}),
        ("haswell-0a26", "0x0a26", {"libva-intel-driver"}),
        ("haswell-0a2f-edge", "0x0a2f", {"libva-intel-driver"}),
        ("haswell-0c26", "0x0c26", {"libva-intel-driver"}),
        ("haswell-0d26", "0x0d26", {"libva-intel-driver"}),
        ("cherryview-22b0", "0x22b0", {"libva-intel-driver"}),
        ("braswell-22b1", "0x22b1", {"libva-intel-driver"}),
        ("braswell-22b3", "0x22b3", {"libva-intel-driver"}),
        # iHD (intel-media-driver)
        ("broxton-0a84", "0x0a84", {"intel-media-driver"}),
        ("broadwell-1616", "0x1616", {"intel-media-driver"}),
        ("skylake-1912", "0x1912", {"intel-media-driver"}),
        ("broxton-1a84", "0x1a84", {"intel-media-driver"}),
        ("kaby-lake-5916", "0x5916", {"intel-media-driver"}),
        ("tiger-lake-9a49", "0x9a49", {"intel-media-driver"}),
        ("alder-lake-46a6", "0x46a6", {"intel-media-driver"}),
        ("arc-a770-56a0", "0x56a0", {"intel-media-driver"}),
        ("lunar-lake-64a0", "0x64a0", {"intel-media-driver"}),
        ("panther-lake-b080", "0xb080", {"intel-media-driver"}),
        # Unsupported pre-GM45 / non-i965 / leftovers above 0x1600 -> none
        ("bay-trail-0f30-unsupported", "0x0f30", set()),
        ("915gm-2592", "0x2592", set()),
        ("945gm-27a2", "0x27a2", set()),
        ("g965-29a2", "0x29a2", set()),
        ("gm965-2a02", "0x2a02", set()),
        ("855gm-3582", "0x3582", set()),
        ("atom-e6xx-4108", "0x4108", set()),
        ("poulsbo-8108", "0x8108", set()),
        ("pineview-a011", "0xa011", set()),
        ("malformed-nonhex", "not-a-hex-id", set()),
    ]
    for name, devid, exp in single_cases:
        check_case(f"single-{name}", [("0x8086", devid, "0x030000")], exp)
    print(f"PASS single-gpu-table ({len(single_cases)} cases)")

    # Non-Intel and non-display Intel devices
    check_case("nvidia-only", [("0x10de", "0x13d8", "0x030200")], set())
    check_case("amd-only", [("0x1002", "0x744c", "0x030000")], set())
    check_case(
        "intel-non-display-only",
        [("0x8086", "0x1912", "0x060000"), ("0x8086", "0x15f3", "0x020000")],
        set(),
    )
    check_case("empty-pci", [], set())
    print("PASS non-intel-and-non-display")

    # Hybrid & multi-GPU cases
    check_case(
        "hybrid-haswell-nvidia",
        [("0x8086", "0x0416", "0x030000"), ("0x10de", "0x13d8", "0x030200")],
        {"libva-intel-driver"},
    )
    check_case(
        "hybrid-dual-intel-haswell-arc",
        [("0x8086", "0x0416", "0x030000"), ("0x8086", "0x56a0", "0x038000")],
        {"intel-media-driver", "libva-intel-driver"},
    )
    check_case(
        "dual-ihd-dedup",
        [("0x8086", "0x46a6", "0x030000"), ("0x8086", "0x56a0", "0x030000")],
        {"intel-media-driver"},
    )
    check_case(
        "intel-non-display-plus-braswell",
        [("0x8086", "0x56a0", "0x060000"), ("0x8086", "0x22b1", "0x030000")],
        {"libva-intel-driver"},
    )
    print("PASS hybrid-and-multi-gpu")

    # Seeded RL multi-device permutations
    rng = random.Random(8514)
    ihd_pool = ["0x0a84", "0x1616", "0x1912", "0x46a6", "0x56a0", "0x64a0"]
    i965_pool = ["0x2a42", "0x2e22", "0x0046", "0x0166", "0x0f31", "0x0416", "0x22b1"]
    none_pool = ["0x0f30", "0x27a2", "0x2a02", "0x3582", "0x4108", "0x8108", "0xa011"]
    for i in range(10):
        specs = [
            ("0x8086", rng.choice(ihd_pool), "0x060000"),  # host bridge noise
            ("0x10de", "0x2684", "0x030000"),              # NVIDIA dGPU noise
            ("0x8086", rng.choice(none_pool), "0x030000"), # unsupported Intel
        ]
        exp: set[str] = set()
        if i % 3 in (0, 2):
            specs.append(("0x8086", rng.choice(ihd_pool), "0x030000"))
            exp.add("intel-media-driver")
        if i % 3 in (1, 2):
            specs.append(("0x8086", rng.choice(i965_pool), "0x038000"))
            exp.add("libva-intel-driver")
        rng.shuffle(specs)
        check_case(f"rl-mix-{i}", specs, exp)
    print("PASS rl-permutations (10 cases)")
    print("all checks passed")


if __name__ == "__main__":
    main()
