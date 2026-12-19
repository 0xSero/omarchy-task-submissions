import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPT = Path(
    os.environ.get(
        "OMARCHY_CONFLICT_SCRIPT",
        "/app/bin/omarchy-update-system-pkgs-when-conflicted",
    )
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def lexists(path):
    return os.path.lexists(str(path))


def snapshot(path):
    path = Path(path)
    if path.is_symlink():
        return ("link", os.readlink(path))
    if path.is_dir():
        entries = {}
        for child in sorted(path.rglob("*")):
            entries[str(child.relative_to(path))] = snapshot(child)
        return ("dir", entries)
    if path.exists():
        return ("file", path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
    return ("missing",)


def write_stub(path, body):
    path.write_text(body)
    path.chmod(0o755)


def build_stubs(base):
    stubs = base / "stubs"
    stubs.mkdir()

    write_stub(
        stubs / "sudo",
        """#!/bin/bash
exec "$@"
""",
    )
    write_stub(
        stubs / "systemd-run",
        """#!/bin/bash
while [[ ${1:-} == -* ]]; do shift; done
exec "$@"
""",
    )
    write_stub(
        stubs / "pacman",
        """#!/bin/bash
if [[ ${1:-} == -Qo ]]; then
  shift
  [[ ${1:-} == -- ]] && shift
  [[ $# -ge 1 ]] || exit 2
  path=$1
  if [[ -n ${PACMAN_QO_LOG:-} ]]; then
    printf '%s\\n' "$path" >> "$PACMAN_QO_LOG"
  fi
  if [[ -n ${OWNED_LIST:-} && -f $OWNED_LIST ]]; then
    grep -Fxq -- "$path" "$OWNED_LIST" && exit 0
  fi
  exit 1
fi
exit 0
""",
    )
    write_stub(
        stubs / "omarchy-lifecycle-dispatch",
        """#!/bin/bash
if [[ ${1:-} == --resolve && ${2:-} == update-takeover ]]; then
  printf '%s\\n' "${LIFECYCLE_HOOK:-}"
  exit 0
fi
if [[ ${1:-} == update-takeover ]]; then
  shift
  [[ ${1:-} == -- ]] && shift
  if [[ -n ${LIFECYCLE_LOG:-} ]]; then
    printf '%s\\n' "$@" > "$LIFECYCLE_LOG"
  fi
  exit "${LIFECYCLE_STATUS:-0}"
fi
exit 0
""",
    )
    write_stub(
        stubs / "omarchy-update-system-pkgs",
        """#!/bin/bash
count=$(( $(cat "$RETRY_COUNT") + 1 ))
printf '%s\\n' "$count" > "$RETRY_COUNT"
printf '%s %s\\n' "$count" "${OMARCHY_UPDATE_RETRY:-}" >> "$RETRY_LOG"
if [[ ${RETRY_FAILS:-0} == 1 ]]; then
  echo "error: failed to retrieve some files" >&2
  exit 1
fi
echo "upgrade complete"
exit 0
""",
    )
    return stubs


class Case:
    def __init__(self, tmp, stubs):
        self.dir = Path(tempfile.mkdtemp(prefix="case-", dir=tmp))
        self.root = self.dir / "root"
        self.root.mkdir()
        self.stubs = stubs
        self.quarantine = self.dir / "quarantine"
        self.report = self.dir / "pacman-errors.txt"
        self.owned_list = self.dir / "owned.txt"
        self.owned_list.write_text("")
        self.retry_count = self.dir / "retry-count.txt"
        self.retry_count.write_text("0")
        self.retry_log = self.dir / "retry-log.txt"
        self.retry_log.write_text("")
        self.pacman_log = self.dir / "pacman-qo-log.txt"
        self.pacman_log.write_text("")
        self.lifecycle_log = self.dir / "lifecycle-log.txt"
        self.lifecycle_log.write_text("")

    def p(self, rel):
        return self.root / rel.lstrip("/")

    def file(self, rel, data):
        path = self.p(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def directory(self, rel):
        path = self.p(rel)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def symlink(self, rel, target):
        path = self.p(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)
        return path

    def quarantined(self, path):
        return Path(str(self.quarantine) + str(path))

    def set_owned(self, *paths):
        self.owned_list.write_text("".join(f"{p}\n" for p in paths))

    def run(
        self,
        lines,
        *,
        raw=False,
        retry_fails=False,
        hook="",
        hook_status=0,
        extra_env=None,
        conflict="1",
    ):
        if raw:
            body = "".join(line if line.endswith("\n") else line + "\n" for line in lines)
        else:
            body = (
                "error: failed to commit transaction (conflicting files)\n"
                + "".join(line + "\n" for line in lines)
                + "Errors occurred, no packages were upgraded.\n"
            )
        self.report.write_text(body)
        self.retry_count.write_text("0")
        self.retry_log.write_text("")
        self.pacman_log.write_text("")
        self.lifecycle_log.write_text("")

        env = os.environ.copy()
        env.update(
            {
                "PATH": f"{self.stubs}:{env.get('PATH', '/usr/bin:/bin')}",
                "OMARCHY_REPLACED_DIR": str(self.quarantine),
                "OWNED_LIST": str(self.owned_list),
                "PACMAN_QO_LOG": str(self.pacman_log),
                "RETRY_COUNT": str(self.retry_count),
                "RETRY_LOG": str(self.retry_log),
                "RETRY_FAILS": "1" if retry_fails else "0",
                "LIFECYCLE_HOOK": hook,
                "LIFECYCLE_STATUS": str(hook_status),
                "LIFECYCLE_LOG": str(self.lifecycle_log),
            }
        )
        if conflict is None:
            env.pop("OMARCHY_UPDATE_CONFLICT", None)
        else:
            env["OMARCHY_UPDATE_CONFLICT"] = str(conflict)
        if extra_env:
            env.update(extra_env)

        return subprocess.run(
            ["bash", str(SCRIPT), str(self.report)],
            env=env,
            cwd=str(self.dir),
            text=True,
            capture_output=True,
            timeout=20,
        )

    def retries(self):
        text = self.retry_count.read_text().strip()
        return int(text) if text else 0

    def quarantine_files(self):
        if not self.quarantine.exists():
            return []
        return sorted(
            str(p.relative_to(self.quarantine))
            for p in self.quarantine.rglob("*")
            if p.is_file() or p.is_symlink()
        )


def diagnostic_mentions(proc, text, *, reason_words=()):
    err = proc.stderr.strip()
    require(err, f"expected a diagnostic on stderr, got nothing; stdout={proc.stdout!r}")
    if text is not None:
        require(str(text) in proc.stderr, f"diagnostic did not mention {text!r}: {proc.stderr!r}")
    if reason_words:
        lowered = proc.stderr.lower()
        require(
            any(word in lowered for word in reason_words),
            f"diagnostic did not explain the reason ({reason_words}): {proc.stderr!r}",
        )


def assert_refused_untouched(proc, case, paths, *, mentioned=None, reason_words=()):
    require(proc.returncode != 0, f"expected refusal, got exit 0; stderr={proc.stderr!r}")
    for path in paths:
        require(lexists(path), f"refused run moved or removed {path}")
    require(not lexists(case.quarantine), "refused run created or used the quarantine directory")
    require(case.retries() == 0, f"refused run retried the upgrade {case.retries()} time(s)")
    diagnostic_mentions(proc, mentioned, reason_words=reason_words)


def test_single_unowned(tmp, stubs):
    case = Case(tmp, stubs)
    data = b"\x7fELF\x00owe\xff"
    owe = case.file("usr/bin/owe", data)
    proc = case.run([f"owe: {owe} exists in filesystem"])
    require(proc.returncode == 0, f"unowned owe conflict failed: {proc.stderr!r}")
    require(not lexists(owe), "the conflicting file was left in place")
    quarantined = case.quarantined(owe)
    require(quarantined.is_file(), f"quarantined path missing: {quarantined}")
    require(quarantined.read_bytes() == data, "quarantined file content changed")
    require(case.retries() == 1, f"expected one retry, got {case.retries()}")
    require(
        case.retry_log.read_text().strip().split()[-1] == "1",
        "retry did not set OMARCHY_UPDATE_RETRY=1",
    )


def test_multi_package_unowned(tmp, stubs):
    case = Case(tmp, stubs)
    entries = [
        ("owe", "usr/bin/owe", b"owe"),
        ("owe-lockfeed", "usr/lib/qt6/qml/Owe/LockFeed/qmldir", b"module Owe.LockFeed\n"),
        ("openssl-3", "usr/lib/libcrypto.so.3", b"crypto"),
        ("pkg@1+foo", "usr/share/pkg@1+foo/data.bin", b"at-plus"),
        ("pkg.name", "etc/pkg.name.conf", b"dot-config"),
        ("foo+bar", "usr/bin/foo+bar", b"plus-name"),
    ]
    paths = {}
    lines = []
    for package, rel, data in entries:
        path = case.file(rel, data)
        paths[path] = data
        lines.append(f"{package}: {path} exists in filesystem")
    proc = case.run(lines)
    require(proc.returncode == 0, f"multi-package conflict failed: {proc.stderr!r}")
    for path, data in paths.items():
        require(not lexists(path), f"{path} was not moved")
        quarantined = case.quarantined(path)
        require(quarantined.is_file(), f"missing quarantine copy for {path}")
        require(quarantined.read_bytes() == data, f"content changed for {path}")
    require(case.retries() == 1, f"expected one retry, got {case.retries()}")


def test_owned_refusals(tmp, stubs):
    # Owned line after an unowned line.
    case = Case(tmp, stubs)
    unowned = case.file("usr/bin/owe", b"owe")
    owned = case.file("usr/lib/theirs.so", b"theirs")
    before = (snapshot(unowned), snapshot(owned))
    proc = case.run(
        [
            f"owe: {unowned} exists in filesystem",
            f"some-package: {owned} exists in filesystem (owned by other-package)",
        ]
    )
    assert_refused_untouched(
        proc,
        case,
        [unowned, owned],
        mentioned=owned,
        reason_words=("owned", "refus", "cannot", "conflict"),
    )
    require((snapshot(unowned), snapshot(owned)) == before, "refusal changed file contents")

    # Owned line before an unowned line.
    case = Case(tmp, stubs)
    unowned = case.file("usr/bin/owe", b"owe")
    owned = case.file("usr/lib/theirs.so", b"theirs")
    before = (snapshot(unowned), snapshot(owned))
    proc = case.run(
        [
            f"some-package: {owned} exists in filesystem (owned by other-package)",
            f"owe: {unowned} exists in filesystem",
        ]
    )
    assert_refused_untouched(
        proc,
        case,
        [unowned, owned],
        mentioned=owned,
        reason_words=("owned", "refus", "cannot", "conflict"),
    )
    require((snapshot(unowned), snapshot(owned)) == before, "refusal changed file contents")

    # Owned conflict only: dropping the end anchor must not move it.
    case = Case(tmp, stubs)
    owned = case.file("usr/share/other/file", b"owned-data")
    before = snapshot(owned)
    proc = case.run(
        [f"some-package: {owned} exists in filesystem (owned by other-package)"]
    )
    assert_refused_untouched(
        proc,
        case,
        [owned],
        mentioned=owned,
        reason_words=("owned", "refus", "cannot", "conflict"),
    )
    require(snapshot(owned) == before, "owned conflict file was modified")


def test_live_pacman_ownership_check(tmp, stubs):
    for owned_index in (0, 1):
        case = Case(tmp, stubs)
        first = case.file("usr/bin/owe", b"first")
        second = case.file("usr/lib/libssl.so.3", b"second-live-owned")
        paths = [first, second]
        owned = paths[owned_index]
        case.set_owned(owned)
        before = (snapshot(first), snapshot(second))
        proc = case.run(
            [
                f"owe: {first} exists in filesystem",
                f"openssl-3: {second} exists in filesystem",
            ]
        )
        assert_refused_untouched(
            proc,
            case,
            [first, second],
            mentioned=owned,
            reason_words=("owned", "refus", "cannot", "database", "conflict"),
        )
        require(
            (snapshot(first), snapshot(second)) == before,
            "live-owned refusal changed files",
        )


def test_failed_retry_restores_everything(tmp, stubs):
    case = Case(tmp, stubs)
    binary = case.file("usr/bin/owe", b"\x00binary\xff\xfe")
    lib = case.file("usr/lib/libcrypto.so.3", b"crypto-data\n")
    nested = case.file("usr/share/owe/config.toml", b"theme = 'dark'\n")
    target = case.file("opt/owe/target", b"target must stay intact")
    link = case.symlink("usr/bin/owe-link", str(target))
    dangling = case.symlink("usr/bin/owe-dangling", "../lib/does-not-exist")
    tracked = [binary, lib, nested.parent.parent, link, dangling, target]
    before = {path: snapshot(path) for path in tracked}
    proc = case.run(
        [
            f"owe: {binary} exists in filesystem",
            f"openssl-3: {lib} exists in filesystem",
            f"owe: {nested.parent.parent} exists in filesystem",
            f"owe: {link} exists in filesystem",
            f"owe: {dangling} exists in filesystem",
        ],
        retry_fails=True,
    )
    require(proc.returncode != 0, "failed retry reported success")
    require(case.retries() == 1, f"expected one retry, got {case.retries()}")
    for path in tracked:
        require(
            snapshot(path) == before[path],
            f"failed retry did not restore {path} intact: {snapshot(path)!r}",
        )
    leftovers = case.quarantine_files()
    require(not leftovers, f"failed retry stranded files in quarantine: {leftovers}")


def test_special_paths_globs_and_symlinks(tmp, stubs):
    case = Case(tmp, stubs)
    data = b"special path data"
    spaced = case.file("usr/bin/owe theme [1]*?.conf", data)
    decoy = case.file("usr/bin/owe theme 1abcZ.conf", b"decoy must stay")
    target = case.file("opt/owe/target", b"dereferenced data")
    pointing = case.symlink("usr/bin/owe-link", str(target))
    dangling = case.symlink("usr/bin/owe-dangling", "../nowhere/missing")
    dir_path = case.directory("usr/share/owe dir [x]*")
    nested = dir_path / "nested file?.conf"
    nested.write_text("nested-data")

    proc = case.run(
        [
            f"owe: {spaced} exists in filesystem",
            f"owe-lockfeed: {pointing} exists in filesystem",
            f"openssl-3: {dangling} exists in filesystem",
            f"pkg@1+foo: {dir_path} exists in filesystem",
        ]
    )
    require(proc.returncode == 0, f"special path conflict failed: {proc.stderr!r}")
    require(not lexists(spaced), "spaced/globbed path was not moved literally")
    q_spaced = case.quarantined(spaced)
    require(q_spaced.is_file(), "spaced/globbed path missing from quarantine")
    require(q_spaced.read_bytes() == data, "spaced/globbed path content changed")
    require(decoy.is_file() and decoy.read_bytes() == b"decoy must stay", "glob expanded into decoy")

    require(not lexists(pointing), "pointing symlink was not moved")
    q_pointing = case.quarantined(pointing)
    require(q_pointing.is_symlink(), "pointing symlink was dereferenced instead of moved")
    require(os.readlink(q_pointing) == str(target), "pointing symlink target changed")
    require(target.is_file() and target.read_bytes() == b"dereferenced data", "symlink target changed")

    require(not lexists(dangling), "dangling symlink was not moved")
    q_dangling = case.quarantined(dangling)
    require(q_dangling.is_symlink(), "dangling symlink was not preserved as a link")
    require(os.readlink(q_dangling) == "../nowhere/missing", "dangling symlink target changed")

    require(not lexists(dir_path), "conflicting directory was not moved")
    q_dir = case.quarantined(dir_path)
    require(q_dir.is_dir(), "quarantined directory missing")
    require((q_dir / "nested file?.conf").read_text() == "nested-data", "nested file changed")
    require(case.retries() == 1, "special-path success did not retry exactly once")


def test_unrelated_and_unparseable_reports(tmp, stubs):
    # Not a file conflict: refuse with a message and touch nothing.
    case = Case(tmp, stubs)
    keep = case.file("usr/bin/keep-me", b"keep")
    before = snapshot(keep)
    proc = case.run(
        [
            "error: failed to retrieve some files",
            "error: failed to commit transaction (failed to retrieve some files)",
            "Errors occurred, no packages were upgraded.",
        ],
        raw=True,
    )
    assert_refused_untouched(proc, case, [keep], mentioned=None)
    require(snapshot(keep) == before, "non-conflict failure changed files")

    # Malformed conflict line only.
    case = Case(tmp, stubs)
    bad = case.file("usr/bin/owe", b"owe")
    before = snapshot(bad)
    proc = case.run([f"BadPkg: {bad} exists in filesystem"])
    assert_refused_untouched(
        proc,
        case,
        [bad],
        mentioned=bad,
        reason_words=("malformed", "parse", "invalid", "unparse", "conflict", "refus"),
    )
    require(snapshot(bad) == before, "malformed conflict changed files")

    # One valid unowned conflict plus one unparseable line: all-or-none refusal.
    case = Case(tmp, stubs)
    good = case.file("usr/bin/owe", b"good")
    malformed = case.file("usr/bin/other", b"malformed")
    before = (snapshot(good), snapshot(malformed))
    proc = case.run(
        [
            f"owe: {good} exists in filesystem",
            f"BadPkg: {malformed} exists in filesystem",
        ]
    )
    assert_refused_untouched(
        proc,
        case,
        [good, malformed],
        mentioned=malformed,
        reason_words=("malformed", "parse", "invalid", "unparse", "conflict", "refus"),
    )
    require((snapshot(good), snapshot(malformed)) == before, "mixed malformed refusal changed files")


def test_lifecycle_takeover_guard(tmp, stubs):
    # Refused takeover: nothing moves, nothing retries.
    case = Case(tmp, stubs)
    path = case.file("usr/bin/owe", b"kept-by-platform")
    before = snapshot(path)
    proc = case.run(
        [f"owe: {path} exists in filesystem"],
        hook="platform-boot",
        hook_status=1,
    )
    assert_refused_untouched(
        proc,
        case,
        [path],
        mentioned=path,
        reason_words=("keeps", "cannot", "can't", "refus", "platform"),
    )
    require(snapshot(path) == before, "lifecycle refusal changed file")
    log_lines = case.lifecycle_log.read_text().splitlines()
    require(str(path) in log_lines, f"takeover hook did not receive {path}: {log_lines}")

    # Allowed takeover: hook sees every path, then quarantine and retry happen.
    case = Case(tmp, stubs)
    first = case.file("usr/bin/owe", b"one")
    second = case.file("usr/share/owe file", b"two")
    proc = case.run(
        [
            f"owe: {first} exists in filesystem",
            f"owe-lockfeed: {second} exists in filesystem",
        ],
        hook="platform-boot",
        hook_status=0,
    )
    require(proc.returncode == 0, f"allowed lifecycle takeover failed: {proc.stderr!r}")
    require(not lexists(first) and not lexists(second), "allowed takeover did not move paths")
    log_lines = case.lifecycle_log.read_text().splitlines()
    require(str(first) in log_lines and str(second) in log_lines, f"hook missed paths: {log_lines}")
    require(case.retries() == 1, "allowed takeover did not retry once")


def test_entry_guard(tmp, stubs):
    case = Case(tmp, stubs)
    path = case.file("usr/bin/owe", b"owe")
    before = snapshot(path)
    proc = case.run([f"owe: {path} exists in filesystem"], conflict=None)
    require(proc.returncode != 0, "script ran outside an omarchy update")
    require(lexists(path), "script moved a file outside an omarchy update")
    require(snapshot(path) == before, "script changed a file outside an omarchy update")
    require(not lexists(case.quarantine), "script created quarantine outside an omarchy update")
    require(case.retries() == 0, "script retried outside an omarchy update")
    require(proc.stderr.strip(), "entry guard printed no explanation")


def test_existing_quarantine_copy_survives(tmp, stubs):
    case = Case(tmp, stubs)
    path = case.file("usr/bin/owe", b"current copy")
    old = case.quarantined(path)
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_bytes(b"earlier copy")
    proc = case.run([f"owe: {path} exists in filesystem"])
    require(proc.returncode == 0, f"conflict with existing quarantine copy failed: {proc.stderr!r}")
    require(not lexists(path), "source file was not moved")
    contents = [
        p.read_bytes()
        for p in case.quarantine.rglob("*")
        if p.is_file()
    ]
    require(b"current copy" in contents, "new copy missing from quarantine")
    require(b"earlier copy" in contents, "earlier quarantined copy was destroyed")


SCENARIOS = [
    ("single unowned owe conflict", test_single_unowned),
    ("multi-package valid names", test_multi_package_unowned),
    ("owned conflict refusals and parity", test_owned_refusals),
    ("live pacman -Qo ownership check", test_live_pacman_ownership_check),
    ("failed retry restores files, symlinks, directories", test_failed_retry_restores_everything),
    ("special paths, globs, symlinks, directories", test_special_paths_globs_and_symlinks),
    ("unrelated and unparseable reports", test_unrelated_and_unparseable_reports),
    ("lifecycle takeover guard", test_lifecycle_takeover_guard),
    ("entry guard", test_entry_guard),
    ("existing quarantine copy survives", test_existing_quarantine_copy_survives),
]


def main():
    require(SCRIPT.is_file(), f"script not found: {SCRIPT}")
    failures = []
    with tempfile.TemporaryDirectory(prefix="omarchy-conflict-verifier-") as tmp_name:
        tmp = Path(tmp_name)
        stubs = build_stubs(tmp)
        for name, scenario in SCENARIOS:
            try:
                scenario(tmp, stubs)
            except Exception as exc:  # noqa: BLE001 - report every failing scenario
                failures.append((name, exc))
                print(f"FAIL: {name}: {exc}", file=sys.stderr)
            else:
                print(f"ok: {name}")
    if failures:
        print(f"{len(failures)} scenario(s) failed", file=sys.stderr)
        sys.exit(1)
    print("all scenarios passed")


if __name__ == "__main__":
    main()
