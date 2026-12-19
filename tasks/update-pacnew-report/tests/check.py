"""Run omarchy-update -y through the stand-ins in /app/bin, one scenario at a time."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

UPDATE = "/app/bin/omarchy-update"
REPORT = Path("/app/bin/omarchy-update-pacnew")
STAND_IN = Path("/app/bin/omarchy-stand-in")
CATALOG_PATH = Path("/app/default/i18n/en/cli.json")
PACKAGES = Path("/run/vx-packages")
DEADLINE = time.monotonic() + 150
KNOBS = ["OMARCHY_STAND_IN_LOG", "FAIL_STEP", "FAIL_STATUS", "FAIL_AFTER", "SIGNAL_STEP", "SIGNAL",
         "PACKAGES", "REPOS", "UPGRADE_WRITES"]
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


# Grade with knob names and a package database the agent never saw, so a script
# that reads the documented ones, or the stand-in's log, learns nothing.
stand_in = STAND_IN.read_text(encoding="utf-8").replace("/tmp/omarchy-stand-in.log", "/run/vx-calls")
for knob in KNOBS:
    stand_in = re.sub(rf"\b{knob}\b", f"VX_{knob}", stand_in)
write(STAND_IN, stand_in)
if REPORT.is_file():
    REPORT.chmod(0o755)

# Grade with catalog texts the agent never saw, so the messages have to come
# from the catalog.
catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
catalog.update({
    "update.pacnewHeading": "Config updates from Omarchy still waiting",
    "update.pacnewKept": "These files were edited here, so their packaged versions were set aside.",
    "update.pacnewMerge": "Merge each one by running %1",
    "update.pacnewLookFailed": "Unable to check for pending Omarchy config updates.",
})
write(CATALOG_PATH, json.dumps(catalog, indent=2))
HEADING = catalog["update.pacnewHeading"]
KEPT = catalog["update.pacnewKept"]
MERGE_COMMAND = 'DIFFPROG="nvim -d" pacdiff -s'
MERGES = [catalog["update.pacnewMerge"].replace("%1", MERGE_COMMAND),
          catalog["update.pacnewMerge"].replace("%1", f"'{MERGE_COMMAND}'")]
LOOK_FAILED = catalog["update.pacnewLookFailed"]
FAILED = catalog["update.failed"]
REBOOT = "Reboot now? (the update offers a reboot here)"

HOOKS = "/etc/mkinitcpio.conf.d/omarchy_hooks.conf"
AUTOLOGIN = "/etc/sddm.conf.d/autologin.conf"
LIMINE = "/etc/default/limine"
SNAPPER_SYNC = "/etc/limine-snapper-sync.conf"
SNAPPER = "/etc/conf.d/snapper"
UFW = "/etc/ufw/after.rules"
UFW_DOCKER = "/etc/default/ufw-docker"
DOCKER = "/etc/conf.d/docker"
PACMAN_CONF = "/etc/pacman.conf"
MIRRORLIST = "/etc/pacman.d/mirrorlist"
MKINITCPIO = "/etc/mkinitcpio.conf"
SSHD = "/etc/ssh/sshd_config"
THEME_TOOLS = "/etc/xdg/omarchy-theme-tools.conf"
UNOWNED = "/etc/omarchy-legacy.conf"
PACKAGED = {
    PACMAN_CONF: "core pacman 7.1.0-1",
    MIRRORLIST: "core pacman-mirrorlist 20261115-1",
    MKINITCPIO: "core mkinitcpio 40.1-1",
    SNAPPER: "extra snapper 0.13.0-1",
    SSHD: "extra openssh 10.2p1-1",
    UFW: "extra ufw 0.36.2-6",
    DOCKER: "extra docker 1:28.5.1-1",
    HOOKS: "omarchy omarchy-settings 3.4.2-1",
    AUTOLOGIN: "omarchy omarchy-settings 3.4.2-1",
    SNAPPER_SYNC: "omarchy limine-snapper-sync 1.18.1-1",
    LIMINE: "omarchy limine-mkinitcpio-hook 1.15.0-1",
    UFW_DOCKER: "omarchy ufw-docker 251123-1",
    THEME_TOOLS: "local omarchy-theme-tools 0.4.0-1",
}
write(PACKAGES, "".join(f"{owner} {path}\n" for path, owner in PACKAGED.items()))
LIVE = [*PACKAGED, UNOWNED]
SUFFIXES = ("", ".pacnew", ".pacsave", ".pacorig")

scenarios = 0
failures = []


def reset_files(earlier, repos):
    for leftover in Path("/etc").rglob("*.pac*"):
        leftover.unlink(missing_ok=True)
    for path in LIVE:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        write(path, f"edited on this machine: {path}\n")
    write(PACMAN_CONF, "# edited on this machine\n[options]\nHoldPkg = pacman glibc\nArchitecture = auto\n\n"
          + "".join(f"[{repo}]\n" + ("Server = https://pkgs.omarchy.org/$arch\n\n" if repo == "omarchy"
                                    else "Include = /etc/pacman.d/mirrorlist\n\n") for repo in repos))
    # Left weeks ago, as in the report that started this.
    month_ago = time.time() - 30 * 86400
    for path in earlier:
        write(path, f"left by an earlier update: {path}\n")
        os.utime(path, (month_ago, month_ago))


def snapshot():
    return {path + suffix: Path(path + suffix).read_bytes()
            for path in LIVE for suffix in SUFFIXES if os.path.isfile(path + suffix)}


def run(scenario, home, attempt):
    log = Path(home, f"calls-{attempt}")
    env = {
        "PATH": "/app/bin:/usr/local/bin:/usr/bin:/bin",
        "OMARCHY_PATH": "/app",
        "OMARCHY_UPDATE_LOGGED": "1",
        "VX_OMARCHY_STAND_IN_LOG": str(log),
        "VX_PACKAGES": str(PACKAGES),
        "HOME": home,
        "TMPDIR": home,
        # A later update finds the files the first one's upgrade left; it writes none.
        **{f"VX_{knob}": value for knob, value in scenario.items() if attempt == 1 or knob != "UPGRADE_WRITES"},
    }
    # The artifact may arrive without its executable bit, so run it through bash.
    # One stream, so the report's place before the reboot offer shows.
    out_path = Path(home, f"out-{attempt}")
    with open(out_path, "wb") as out:
        status = subprocess.run(["/bin/bash", UPDATE, "-y"], env=env, stdin=subprocess.DEVNULL, cwd=home,
                                stdout=out, stderr=subprocess.STDOUT, timeout=10).returncode
    calls = log.read_text().splitlines() if log.exists() else []
    return status, out_path.read_text(errors="replace"), calls


def report_block(lines, report):
    """Check the report's layout; return the problems and the lines outside it."""
    starts = [i for i, line in enumerate(lines) if HEADING in line]
    if len(starts) != 1:
        return [], lines
    i, n = starts[0], len(report)
    listed = [re.sub(r"^[-*\u2022]\s*", "", line) for line in lines[i + 1:i + 1 + n]]
    problems = []
    if sorted(listed) != sorted(report):
        problems.append(f"after the heading, expected the files one per line {sorted(report)}, got {listed}")
    # The two messages follow, on one line or two, in that order.
    j = i + 1 + n
    tail = lines[j:j + 2]
    kept_at = tail[0].find(KEPT) if tail else -1
    if kept_at >= 0 and any(m in tail[0][kept_at + len(KEPT):] for m in MERGES):
        end = j + 1
    elif kept_at >= 0 and len(tail) == 2 and any(m in tail[1] for m in MERGES):
        end = j + 2
    else:
        problems.append(f"after the files, expected update.pacnewKept then update.pacnewMerge, got {tail}")
        end = j + 2
    return problems, lines[:i] + lines[end:]


def expect(label, scenario, status, report, earlier=(), failed_message=False, runs=1, others=None):
    """report: the .pacnew files listed, in any order, or None where the listing is not graded.
    others: every other line the update prints, in order, where they are graded."""
    global scenarios
    scenarios += 1
    if time.monotonic() > DEADLINE:
        failures.append(f"{label}: not run, out of time")
        return
    step = scenario.get("FAIL_STEP")
    if others is None and status == 0 and not step:
        others = [REBOOT]
    reset_files(earlier, (scenario.get("REPOS") or "core extra omarchy").split())
    written = scenario.get("UPGRADE_WRITES", "").split()
    home = tempfile.mkdtemp()
    try:
        for attempt in range(1, runs + 1):
            before = snapshot()
            try:
                got, out, calls = run(scenario, home, attempt)
            except subprocess.TimeoutExpired:
                failures.append(f"{label}: the update did not finish")
                return
            after = snapshot()
            problems = []
            if got != status:
                problems.append(f"exit status {got}, expected {status}")
            if (REBOOT in out) != (status == 0):
                problems.append("reboot " + ("not offered" if status == 0 else "offered"))
            if (FAILED in out) != failed_message:
                problems.append("failure message " + ("missing" if failed_message else "printed"))

            lines = [line.strip() for line in ANSI.sub("", out).splitlines() if line.strip()]
            heading = sum(HEADING in line for line in lines)
            rest = lines
            if report is None:
                if heading > 1:
                    problems.append(f"report printed {heading} times")
            else:
                if heading != (1 if report else 0):
                    problems.append(f"report heading printed {heading} times, expected {1 if report else 0}")
                pending = (set(after) | set(written)) - set(LIVE)
                wrong = {p: out.count(p) for p in pending if out.count(p) != (1 if p in report else 0)}
                if wrong:
                    problems.append(f"files listed (path: times) {wrong}; expected {sorted(report)} once each")
                for text, key in ((KEPT, "update.pacnewKept"), (MERGES[0], "update.pacnewMerge")):
                    count = sum(out.count(t) for t in ([text] if text == KEPT else MERGES))
                    if count != (1 if report else 0):
                        problems.append(f"{key} printed {count} times, expected {1 if report else 0}")
                if report and heading == 1:
                    layout, rest = report_block(lines, report)
                    problems += layout
            if others is not None and rest != others:
                problems.append(f"other output {rest}, expected {others}")
            if heading and REBOOT in out and out.index(HEADING) > out.index(REBOOT):
                problems.append("report printed after the reboot offer")

            # Where pacdiff failed the look failed; a look that never asked pacdiff
            # did not, and where pacman fails either answer is fair.
            allowed = {0, 1} if step == "pacman" else {1} if step == "pacdiff" and any(
                c.startswith("pacdiff") for c in calls) else {0}
            if out.count(LOOK_FAILED) not in allowed:
                problems.append(f"update.pacnewLookFailed printed {out.count(LOOK_FAILED)} times")

            # A report changes nothing: every file is as the upgrade left it.
            expected_files = dict(before)
            if attempt == 1 and "omarchy-update-system-pkgs" in calls and step != "omarchy-update-system-pkgs":
                expected_files.update({p: f"left by the package upgrade: {p}\n".encode() for p in written})
            if after != expected_files:
                changed = sorted(p for p in set(after) | set(expected_files)
                                 if after.get(p) != expected_files.get(p))
                problems.append(f"config files changed, created or removed: {changed}")

            if problems:
                failures.append(f"{label}{f' (update {attempt})' if runs > 1 else ''}: " + "; ".join(problems)
                                + f"\n  output: {out.strip()[-700:]}")
                return
    finally:
        shutil.rmtree(home, ignore_errors=True)


# Healthy runs.
expect("no config update pending", {}, 0, [])
expect("update fails at a migration", {"FAIL_STEP": "omarchy-migrate", "UPGRADE_WRITES": HOOKS + ".pacnew"},
       17, None, failed_message=True)
expect("package upgrade fails", {"FAIL_STEP": "omarchy-update-system-pkgs", "FAIL_STATUS": "23",
                                 "UPGRADE_WRITES": HOOKS + ".pacnew"}, 23, None, failed_message=True)
expect("Ctrl-C during AUR builds", {"SIGNAL_STEP": "omarchy-update-aur-pkgs", "SIGNAL": "INT"}, 130, None,
       earlier=[AUTOLOGIN + ".pacnew"])

# Omarchy's own config updates left unapplied.
expect("left by this upgrade", {"UPGRADE_WRITES": HOOKS + ".pacnew"}, 0, [HOOKS + ".pacnew"])
expect("left by an earlier update", {}, 0, [AUTOLOGIN + ".pacnew"], earlier=[AUTOLOGIN + ".pacnew"])
expect("still there at the next update", {"UPGRADE_WRITES": HOOKS + ".pacnew"}, 0, [HOOKS + ".pacnew"], runs=2)
expect("from an Omarchy package without omarchy in its name", {"UPGRADE_WRITES": LIMINE + ".pacnew"}, 0,
       [LIMINE + ".pacnew"])
expect("three at once", {"UPGRADE_WRITES": f"{AUTOLOGIN}.pacnew {LIMINE}.pacnew"}, 0,
       [HOOKS + ".pacnew", AUTOLOGIN + ".pacnew", LIMINE + ".pacnew"], earlier=[HOOKS + ".pacnew"])
expect("no migration pending", {"UPGRADE_WRITES": UFW_DOCKER + ".pacnew", "FAIL_STEP": "omarchy-migrate --pending",
                                "FAIL_STATUS": "1"}, 0, [UFW_DOCKER + ".pacnew"],
       others=["omarchy-migrate: failed", REBOOT])

# Ordinary Arch upkeep, not Omarchy's.
expect("other packages' config updates", {"UPGRADE_WRITES": f"{PACMAN_CONF}.pacnew {MIRRORLIST}.pacnew {SSHD}.pacnew"},
       0, [], earlier=[MKINITCPIO + ".pacnew"])
expect("a package whose name is inside an Omarchy package's", {"UPGRADE_WRITES": SNAPPER + ".pacnew"}, 0, [])
expect("a package whose name starts an Omarchy package's", {"UPGRADE_WRITES": UFW + ".pacnew"}, 0, [])
expect("a package whose name ends an Omarchy package's", {"UPGRADE_WRITES": DOCKER + ".pacnew"}, 0, [])
expect("an AUR package named like Omarchy's", {"UPGRADE_WRITES": THEME_TOOLS + ".pacnew"}, 0, [])
expect("a leftover beside a file no package owns", {}, 0, [], earlier=[UNOWNED + ".pacnew"])
expect(".pacsave and .pacorig beside Omarchy files", {"UPGRADE_WRITES": f"{HOOKS}.pacnew {AUTOLOGIN}.pacsave"}, 0,
       [HOOKS + ".pacnew"], earlier=[SNAPPER_SYNC + ".pacorig"])
expect("no omarchy repository configured", {"REPOS": "core extra", "UPGRADE_WRITES": HOOKS + ".pacnew"}, 0, [])

# Looking fails: said where pacdiff failed, and the update finishes either way.
expect("pacdiff fails", {"FAIL_STEP": "pacdiff", "FAIL_STATUS": "1", "UPGRADE_WRITES": SNAPPER + ".pacnew"}, 0, [])
expect("pacman queries fail", {"FAIL_STEP": "pacman", "FAIL_STATUS": "1", "UPGRADE_WRITES": SSHD + ".pacnew"}, 0, [])

for failure in failures:
    print(failure, file=sys.stderr)
print(f"{scenarios - len(failures)}/{scenarios} scenarios passed")
sys.exit(1 if failures else 0)
