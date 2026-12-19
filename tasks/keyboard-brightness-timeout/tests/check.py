"""Separate, offline verifier for omarchy-brightness-keyboard (PR #6760)."""

import os
import random
import shutil
import subprocess
from pathlib import Path

SCRIPT = "/app/omarchy/bin/omarchy-brightness-keyboard"
WORK = Path("/logs/verifier/cases")


class Case:
    def __init__(self, name: str, initial: int = 2, max_level: int = 2, device: str = "dell::kbd_backlight"):
        self.name = name
        self.dir = WORK / name
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.home = self.dir / "home"
        self.state_home = self.home / ".local/state"
        self.runtime = self.dir / "run"
        self.leds = self.dir / "leds"
        self.fx = self.dir / "fx"
        for d in (self.state_home / "omarchy", self.runtime, self.leds, self.fx):
            d.mkdir(parents=True)
        if device:
            (self.leds / device).mkdir()
        self.brightness_file = self.fx / "brightness"
        self.max_file = self.fx / "max"
        self.calls_file = self.fx / "calls"
        self.osd_file = self.fx / "osd"
        self.brightness_file.write_text(f"{initial}\n")
        self.max_file.write_text(f"{max_level}\n")
        self.calls_file.write_text("")
        self.osd_file.write_text("")

    def hw_brightness(self) -> int:
        return int(self.brightness_file.read_text().strip())

    def hw_timeout(self) -> None:
        """Simulate firmware idle timeout setting backlight to 0."""
        self.brightness_file.write_text("0\n")

    def clear_logs(self) -> None:
        self.calls_file.write_text("")
        self.osd_file.write_text("")

    def calls(self) -> list[str]:
        return [l for l in self.calls_file.read_text().splitlines() if l.strip()]

    def osd(self) -> list[str]:
        return [l for l in self.osd_file.read_text().splitlines() if l.strip()]

    def run(self, *args: str, no_osd: bool = True, extra_env: dict | None = None) -> subprocess.CompletedProcess:
        cmd = [SCRIPT] + (["--no-osd"] if no_osd else []) + list(args)
        env = {
            "HOME": str(self.home),
            "XDG_STATE_HOME": str(self.state_home),
            "XDG_RUNTIME_DIR": str(self.runtime),
            "OMARCHY_LEDS_PATH": str(self.leds),
            "BRIGHTNESS_FIXTURE": str(self.fx),
            "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8",
        }
        if extra_env:
            env.update(extra_env)
        return subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10.0)


def test_timeout_before_first_lock_and_no_redundant_zero() -> None:
    c = Case("timeout-before-first-lock", initial=0, max_level=2)
    assert c.run("up").returncode == 0
    assert c.hw_brightness() == 1
    c.hw_timeout()
    c.clear_logs()

    assert c.run("off").returncode == 0
    assert c.run("off").returncode == 0
    assert not any(l.endswith("set 0") for l in c.calls()), (
        f"{c.name}: blanking an already timed-out keyboard sent redundant set 0: {c.calls()}"
    )

    assert c.run("restore").returncode == 0
    assert c.hw_brightness() == 1, f"{c.name}: expected 1 after restore, got {c.hw_brightness()}"

    # Second restore when already at 1 must not send a redundant set
    c.clear_logs()
    assert c.run("restore").returncode == 0
    assert not any(" set " in l for l in c.calls()), f"{c.name}: redundant set on restore: {c.calls()}"
    print(f"PASS {c.name}")


def test_manual_off_survives_lock_and_restore() -> None:
    c = Case("manual-off-after-lit-lock", initial=2, max_level=2)
    assert c.run("off").returncode == 0
    assert c.run("restore").returncode == 0
    assert c.hw_brightness() == 2

    # User manually turns light down to 0
    assert c.run("down").returncode == 0
    assert c.run("down").returncode == 0
    assert c.hw_brightness() == 0

    assert c.run("off").returncode == 0
    assert c.run("restore").returncode == 0
    assert c.hw_brightness() == 0, f"{c.name}: manual off was resurrected to {c.hw_brightness()}!"

    # Also via cycle -> 0
    c2 = Case("cycle-to-zero", initial=2, max_level=2)
    assert c2.run("cycle").returncode == 0
    assert c2.hw_brightness() == 0
    assert c2.run("off").returncode == 0
    assert c2.run("restore").returncode == 0
    assert c2.hw_brightness() == 0, f"{c2.name}: cycle-to-zero was resurrected to {c2.hw_brightness()}!"
    print("PASS manual-off-survives-lock-and-restore")


def test_initial_lit_vs_initial_unknown_zero() -> None:
    # Lit first lock seeds state
    c = Case("initial-lit-lock", initial=2, max_level=2)
    assert c.run("off").returncode == 0
    assert c.hw_brightness() == 0
    assert c.run("off").returncode == 0
    assert c.run("restore").returncode == 0
    assert c.hw_brightness() == 2, f"{c.name}: first lit lock lost level"

    # Unknown initial zero stays 0 and doesn't send redundant set
    c2 = Case("initial-unknown-zero", initial=0, max_level=2)
    assert c2.run("off").returncode == 0
    assert c2.run("restore").returncode == 0
    assert c2.hw_brightness() == 0
    assert not any(" set " in l for l in c2.calls()), f"{c2.name}: sent set on unknown zero: {c2.calls()}"
    print("PASS initial-lit-vs-unknown-zero")


def test_hardware_errors_preserve_state() -> None:
    c = Case("hardware-errors", initial=0, max_level=2)
    assert c.run("up").returncode == 0
    assert c.hw_brightness() == 1

    # Failed manual adjustment must fail and preserve saved level 1
    assert c.run("up", extra_env={"FAIL_SET": "1"}).returncode != 0
    c.hw_timeout()
    assert c.run("restore").returncode == 0
    assert c.hw_brightness() == 1, f"{c.name}: failed up corrupted saved level"

    # Failed restore must fail and allow retry
    assert c.run("off").returncode == 0
    assert c.run("restore", extra_env={"FAIL_SET": "1"}).returncode != 0
    assert c.run("restore").returncode == 0
    assert c.hw_brightness() == 1

    # Failed get during off must fail and leave light on
    assert c.run("off", extra_env={"FAIL_GET": "1"}).returncode != 0
    assert c.hw_brightness() == 1
    print("PASS hardware-errors-preserve-state")


def test_wide_range_and_osd_and_no_device() -> None:
    c = Case("wide-range-osd", initial=0, max_level=512)
    assert c.run("up", no_osd=False).returncode == 0
    assert c.hw_brightness() == 51
    assert c.osd() == ["-i keyboard -p 9"], f"{c.name}: unexpected osd: {c.osd()}"

    c_none = Case("no-device", device="")
    assert c_none.run("up").returncode != 0
    print("PASS wide-range-osd-and-no-device")


def test_rl_action_sequences() -> None:
    """Seeded RL simulation over random sequences of manual actions, timeouts, locks, and unlocks."""
    rng = random.Random(6760)
    for idx, max_lvl in enumerate([2, 3, 10, 100, 255, 512]):
        step = max(1, max_lvl // 10)
        init = rng.randint(0, max_lvl)
        c = Case(f"rl-seq-{idx}", initial=init, max_level=max_lvl, device=f"kbd{idx}::kbd_backlight")

        hw = init
        saved: int | None = None

        ops = ["up", "down", "cycle", "timeout", "off", "restore"]
        for _ in range(25):
            op = rng.choice(ops)
            if op == "timeout":
                c.hw_timeout()
                hw = 0
                continue

            c.clear_logs()
            res = c.run(op)
            assert res.returncode == 0, f"{c.name}: op={op} rc={res.returncode} stderr={res.stderr}"

            if op == "up":
                hw = min(max_lvl, hw + step)
                saved = hw
            elif op == "down":
                hw = max(0, hw - step)
                saved = hw
            elif op == "cycle":
                hw = 0 if hw + step > max_lvl else hw + step
                saved = hw
            elif op == "off":
                if hw > 0:
                    saved = hw
                    hw = 0
                else:
                    assert not any(l.endswith("set 0") for l in c.calls()), (
                        f"{c.name}: redundant set 0 when hw already 0"
                    )
            elif op == "restore":
                if saved is not None:
                    if saved == hw:
                        assert not any(" set " in l for l in c.calls()), (
                            f"{c.name}: redundant set on restore when hw==saved=={hw}"
                        )
                    hw = saved

            assert c.hw_brightness() == hw, f"{c.name}: after {op}, expected hw={hw}, got {c.hw_brightness()}"
    print("PASS rl-action-sequences (6 devices x 25 ops)")


def main() -> None:
    assert Path(SCRIPT).is_file(), f"Missing {SCRIPT}"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    test_timeout_before_first_lock_and_no_redundant_zero()
    test_manual_off_survives_lock_and_restore()
    test_initial_lit_vs_initial_unknown_zero()
    test_hardware_errors_preserve_state()
    test_wide_range_and_osd_and_no_device()
    test_rl_action_sequences()
    print("all checks passed")


if __name__ == "__main__":
    main()
