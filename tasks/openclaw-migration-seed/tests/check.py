"""Separate, offline verifier for OpenClaw deferred migrations (PR #14212)."""

import shutil
import subprocess
from pathlib import Path

MIGRATE = "/app/omarchy/bin/omarchy-migrate"
OLD_MIG = Path("/app/omarchy/migrations/1790397381.sh")
NEW_MIG = Path("/app/omarchy/migrations/1792334754.sh")
SEED_DIR = Path("/usr/share/openclaw")
WORK = Path("/logs/verifier/cases")


def set_seed(present: bool) -> None:
    if SEED_DIR.exists():
        shutil.rmtree(SEED_DIR)
    SEED_DIR.mkdir(parents=True)
    if present:
        (SEED_DIR / "install-cli.sh").write_text("#!/bin/bash\nexit 0\n")
        (SEED_DIR / "openclaw.tgz").write_bytes(b"fake-tarball")


class Case:
    def __init__(self, name: str):
        self.name = name
        self.dir = WORK / name
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.omarchy = self.dir / "omarchy"
        self.migs = self.omarchy / "migrations"
        self.state = self.dir / "state"
        self.pkgdb = self.dir / "pkgdb"
        self.migs.mkdir(parents=True)
        self.state.mkdir(parents=True)
        (self.pkgdb / "openclaw-1.0.0-1").mkdir(parents=True)
        self.calls_log = self.dir / "calls.log"
        self.calls_log.write_text("")
        shutil.copy2(OLD_MIG, self.migs / "1790397381.sh")
        shutil.copy2(NEW_MIG, self.migs / "1792334754.sh")

    def add_migration(self, filename: str, content: str) -> None:
        (self.migs / filename).write_text(content)

    def run(self, args: list[str] | None = None, extra_env: dict | None = None) -> subprocess.CompletedProcess:
        env = {
            "HOME": "/home/demo",
            "OMARCHY_PATH": str(self.omarchy),
            "OMARCHY_MIGRATION_STATE": str(self.state),
            "OMARCHY_PACKAGE_DB": str(self.pkgdb),
            "OC_CALLS_LOG": str(self.calls_log),
            "OC_PKG_PRESENT": "1",
            "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8",
        }
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [MIGRATE] + (args or []),
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15.0,
        )

    def calls(self) -> list[str]:
        return [l for l in self.calls_log.read_text().splitlines() if l.strip()]


def test_seed_missing_defers_and_continues_queue() -> None:
    set_seed(False)
    c = Case("seed-missing-defers")
    later_flag = c.dir / "later-ran"
    c.add_migration("1799999999.sh", f'echo ran >"{later_flag}"\n')

    res = c.run()
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert (c.state / "1790397381.sh").is_file(), f"{c.name}: retired 1790397381.sh not marked done"
    assert not (c.state / "1792334754.sh").exists(), f"{c.name}: deferred 1792334754.sh must NOT be marked done"
    assert later_flag.is_file() and (c.state / "1799999999.sh").is_file(), (
        f"{c.name}: later migration was blocked by deferred migration!"
    )
    assert c.calls() == [], f"{c.name}: install-openclaw-cli ran without seed: {c.calls()}"

    # --pending hides deferred migration while package DB is unchanged
    p1 = c.run(["--pending"])
    assert p1.returncode == 1, f"{c.name}: deferred migration still reported pending (out={p1.stdout!r})"

    # Unreadable package DB -> deferred migration counts as pending
    p_unreadable = c.run(["--pending"], extra_env={"OMARCHY_PACKAGE_DB": str(c.dir / "nonexistent-db")})
    assert p_unreadable.returncode == 0 and "1792334754.sh" in p_unreadable.stdout, (
        f"{c.name}: missing pkgdb should surface deferred migration: rc={p_unreadable.returncode} out={p_unreadable.stdout!r}"
    )

    # Package DB changes -> --pending surfaces 1792334754.sh again
    (c.pkgdb / "openclaw-2.0.0-1").mkdir()
    p2 = c.run(["--pending"])
    assert p2.returncode == 0 and "1792334754.sh" in p2.stdout.splitlines(), (
        f"{c.name}: pkgdb change did not re-surface deferred migration: rc={p2.returncode} out={p2.stdout!r}"
    )

    # Now seed arrives -> omarchy-migrate completes 1792334754.sh and marks it done
    set_seed(True)
    res2 = c.run()
    assert res2.returncode == 0, f"{c.name}: second run rc={res2.returncode} stderr={res2.stderr}"
    assert "install-openclaw-cli --now" in c.calls(), f"{c.name}: install-openclaw-cli did not run: {c.calls()}"
    assert (c.state / "1792334754.sh").is_file(), f"{c.name}: 1792334754.sh not marked done after seed arrived"
    p3 = c.run(["--pending"])
    assert p3.returncode == 1, f"{c.name}: pending not empty after completion: {p3.stdout!r}"
    print(f"PASS {c.name}")


def test_bare_exit_75_is_failure_not_deferral() -> None:
    set_seed(True)
    c = Case("bare-exit-75-fails")
    # Remove openclaw migrations so only our synthetic ones run
    (c.migs / "1790397381.sh").unlink()
    (c.migs / "1792334754.sh").unlink()
    later_flag = c.dir / "later-ran"
    c.add_migration("1700000001.sh", "exit 75\n")
    c.add_migration("1700000002.sh", f'echo ran >"{later_flag}"\n')

    res = c.run()
    assert res.returncode == 75, f"{c.name}: bare exit 75 should fail with rc=75, got {res.returncode}"
    assert not (c.state / "1700000001.sh").exists()
    assert not later_flag.exists(), f"{c.name}: bare exit 75 wrongly continued queue"
    print(f"PASS {c.name}")


def test_second_look_within_same_run() -> None:
    set_seed(False)
    c = Case("second-look-same-run")
    # A later migration installs the seed AND updates the package DB during the same omarchy-migrate run
    c.add_migration(
        "1799000000.sh",
        (
            'mkdir -p /usr/share/openclaw\n'
            'printf "#!/bin/bash\\nexit 0\\n" >/usr/share/openclaw/install-cli.sh\n'
            'printf "tgz" >/usr/share/openclaw/openclaw.tgz\n'
            f'mkdir -p "{c.pkgdb}/openclaw-seed-2.0-1"\n'
        ),
    )

    res = c.run()
    assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
    assert "install-openclaw-cli --now" in c.calls(), (
        f"{c.name}: deferred migration did not get a second look after later migration changed pkgdb"
    )
    assert (c.state / "1792334754.sh").is_file(), f"{c.name}: 1792334754.sh not marked done on second look"
    assert c.run(["--pending"]).returncode == 1
    print(f"PASS {c.name}")


def test_rearm_and_validation() -> None:
    set_seed(True)
    c = Case("rearm-and-validate")
    res = c.run()
    assert res.returncode == 0
    assert (c.state / "1792334754.sh").is_file()

    # Rearm clears done marker and waits until pkgdb changes
    r_ok = c.run(["--rearm", "1792334754.sh"])
    assert r_ok.returncode == 0, f"{c.name}: --rearm failed rc={r_ok.returncode}: {r_ok.stderr}"
    assert not (c.state / "1792334754.sh").exists(), f"{c.name}: --rearm did not clear done marker"
    assert c.run(["--pending"]).returncode == 1, f"{c.name}: rearmed migration should wait until pkgdb changes"

    (c.pkgdb / "openclaw-3.0.0-1").mkdir()
    p_after = c.run(["--pending"])
    assert p_after.returncode == 0 and "1792334754.sh" in p_after.stdout.splitlines(), (
        f"{c.name}: rearmed migration not pending after pkgdb change: {p_after.stdout!r}"
    )

    # Reject unsafe --rearm names
    for bad in ("../evil.sh", "sub/mig.sh", "noext", ""):
        r_bad = c.run(["--rearm", bad])
        assert r_bad.returncode != 0, f"{c.name}: accepted unsafe --rearm {bad!r}"
    print(f"PASS {c.name}")


def test_no_openclaw_pkg_noop() -> None:
    set_seed(False)
    c = Case("no-openclaw-pkg")
    res = c.run(extra_env={"OC_PKG_PRESENT": "0"})
    assert res.returncode == 0
    assert (c.state / "1792334754.sh").is_file(), f"{c.name}: should mark done when openclaw not installed"
    assert c.calls() == []
    print(f"PASS {c.name}")


def test_ordinary_failure_stops_queue() -> None:
    c = Case("ordinary-failure-stops")
    (c.migs / "1790397381.sh").unlink()
    (c.migs / "1792334754.sh").unlink()
    later_flag = c.dir / "later-ran"
    c.add_migration("1700000001.sh", "exit 2\n")
    c.add_migration("1700000002.sh", f'echo ran >"{later_flag}"\n')

    res = c.run()
    assert res.returncode == 2
    assert not (c.state / "1700000001.sh").exists()
    assert not later_flag.exists()
    print(f"PASS {c.name}")


def main() -> None:
    for p in (MIGRATE, str(OLD_MIG), str(NEW_MIG)):
        assert Path(p).is_file(), f"Missing {p}"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    test_seed_missing_defers_and_continues_queue()
    test_bare_exit_75_is_failure_not_deferral()
    test_second_look_within_same_run()
    test_rearm_and_validation()
    test_no_openclaw_pkg_noop()
    test_ordinary_failure_stops_queue()
    print("all checks passed")


if __name__ == "__main__":
    main()
