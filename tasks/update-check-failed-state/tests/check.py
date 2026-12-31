#!/usr/bin/env python3
"""Grade omarchy-update-available and the SystemUpdate widget handler."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

SCRIPT = Path("/app/bin/omarchy-update-available")
QML = Path("/app/shell/SystemUpdate.qml")

CHECKUPDATES_STUB = r"""#!/bin/bash
mode="${TEST_CHECKUPDATES:-none}"
case "$mode" in
  ok)
    if [[ -n "${TEST_CHECKUPDATES_OUTPUT:-}" ]]; then
      printf '%s\n' "$TEST_CHECKUPDATES_OUTPUT"
    fi
    exit 0
    ;;
  none)
    exit 2
    ;;
  fail)
    echo "checkupdates: simulated failure" >&2
    exit 1
    ;;
  empty)
    exit 0
    ;;
  *)
    echo "unknown TEST_CHECKUPDATES=$mode" >&2
    exit 99
    ;;
esac
"""

PACMAN_STUB = r"""#!/bin/bash
if [[ "${1:-}" == "-Qq" ]]; then
  name="${2:-}"
  installed="${TEST_INSTALLED_PACKAGE:-}"
  if [[ -n "$installed" && "$name" == "$installed" ]]; then
    printf '%s\n' "$name"
    exit 0
  fi
  exit 1
fi
exit 1
"""

OMARCHY_DONE_STUB = r"""#!/bin/bash
if [[ "${1:-}" == "check" && "${2:-}" == "first-update" ]]; then
  if [[ "${TEST_FIRST_UPDATE:-done}" == "done" ]]; then
    exit 0
  fi
  exit 1
fi
exit 1
"""

GIT_STUB = r"""#!/bin/bash
cmd=""
while (($#)); do
  case "$1" in
    -C|-c)
      shift 2
      ;;
    --*)
      shift
      ;;
    -*)
      shift
      ;;
    *)
      cmd="$1"
      shift
      break
      ;;
  esac
done

behind="${TEST_GIT_BEHIND:-0}"
upstream="${TEST_GIT_UPSTREAM:-origin/quattro}"

case "$cmd" in
  rev-parse)
    if [[ "${TEST_GIT_HAS_UPSTREAM:-}" == "1" || "$behind" != "0" ]]; then
      printf '%s\n' "$upstream"
      exit 0
    fi
    exit 1
    ;;
  fetch)
    exit 0
    ;;
  rev-list)
    printf '%s\n' "$behind"
    exit 0
    ;;
  *)
    exit 1
    ;;
esac
"""

NODE_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");

const qml = fs.readFileSync(process.argv[2], "utf8");
const cases = JSON.parse(process.argv[3]);

function skipString(src, i) {
  const q = src[i];
  i += 1;
  while (i < src.length) {
    if (src[i] === "\\") {
      i += 2;
      continue;
    }
    if (src[i] === q) return i + 1;
    i += 1;
  }
  return i;
}

function skipComment(src, i) {
  if (src[i] === "/" && src[i + 1] === "/") {
    i += 2;
    while (i < src.length && src[i] !== "\n") i += 1;
    return i;
  }
  if (src[i] === "/" && src[i + 1] === "*") {
    i += 2;
    while (i + 1 < src.length && !(src[i] === "*" && src[i + 1] === "/")) i += 1;
    return Math.min(src.length, i + 2);
  }
  return i;
}

function matchBraces(src, openIdx) {
  let depth = 0;
  let i = openIdx;
  while (i < src.length) {
    const skipped = skipComment(src, i);
    if (skipped !== i) {
      i = skipped;
      continue;
    }
    const ch = src[i];
    if (ch === "'" || ch === '"' || ch === "`") {
      i = skipString(src, i);
      continue;
    }
    if (ch === "{") depth += 1;
    else if (ch === "}") {
      depth -= 1;
      if (depth === 0) return i;
    }
    i += 1;
  }
  throw new Error("unbalanced braces in onExited handler");
}

function extractHandler(src) {
  const re = /\bonExited\s*:/g;
  let match;
  while ((match = re.exec(src))) {
    let i = match.index + match[0].length;
    while (i < src.length && /\s/.test(src[i])) i += 1;
    const start = i;
    if (src.startsWith("function", i) || src[i] === "(" || /[A-Za-z_$]/.test(src[i])) {
      const brace = src.indexOf("{", i);
      if (brace < 0) continue;
      const end = matchBraces(src, brace);
      return { kind: "fn", source: src.slice(start, end + 1) };
    }
    if (src[i] === "{") {
      const end = matchBraces(src, i);
      return { kind: "body", source: src.slice(i + 1, end) };
    }
  }
  throw new Error("could not extract onExited handler from SystemUpdate.qml");
}

const handler = extractHandler(qml);

function runCase(prev, exitCode) {
  const state = {
    updateAvailable: prev,
    refreshPending: false,
    refreshed: false,
  };
  const root = {
    get updateAvailable() { return state.updateAvailable; },
    set updateAvailable(v) { state.updateAvailable = !!v; },
    get refreshPending() { return state.refreshPending; },
    set refreshPending(v) { state.refreshPending = !!v; },
    refresh() { state.refreshed = true; },
    bar: null,
  };
  const context = {
    root,
    exitCode,
    Qt: { callLater(fn) { if (typeof fn === "function") fn(); } },
    console,
  };
  context.globalThis = context;
  Object.defineProperty(context, "updateAvailable", {
    configurable: true,
    enumerable: true,
    get() { return state.updateAvailable; },
    set(v) { state.updateAvailable = !!v; },
  });
  Object.defineProperty(context, "refreshPending", {
    configurable: true,
    enumerable: true,
    get() { return state.refreshPending; },
    set(v) { state.refreshPending = !!v; },
  });
  vm.createContext(context);
  if (handler.kind === "fn") {
    vm.runInContext("(" + handler.source + ").call(root, exitCode, 0)", context);
  } else {
    vm.runInContext(
      "(function(exitCode, exitStatus) {\n" + handler.source + "\n}).call(root, exitCode, 0)",
      context
    );
  }
  return !!state.updateAvailable;
}

const results = cases.map((c) => ({
  prev: c.prev,
  exitCode: c.exitCode,
  got: runCase(c.prev, c.exitCode),
  expected: c.expected,
}));
process.stdout.write(JSON.stringify(results));
"""


def fail(message: str) -> None:
    raise SystemExit(message)


def write_stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def run_checker(stub_dir: Path, **overrides: str) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": f"{stub_dir}:/usr/bin:/bin",
        "HOME": "/tmp",
        "LANG": "C",
        "OMARCHY_PATH": overrides.get("OMARCHY_PATH", "/usr/share/omarchy"),
        "TEST_CHECKUPDATES": overrides.get("TEST_CHECKUPDATES", "none"),
        "TEST_CHECKUPDATES_OUTPUT": overrides.get("TEST_CHECKUPDATES_OUTPUT", ""),
        "TEST_INSTALLED_PACKAGE": overrides.get("TEST_INSTALLED_PACKAGE", "omarchy"),
        "TEST_FIRST_UPDATE": overrides.get("TEST_FIRST_UPDATE", "done"),
        "TEST_GIT_BEHIND": overrides.get("TEST_GIT_BEHIND", "0"),
        "TEST_GIT_HAS_UPSTREAM": overrides.get("TEST_GIT_HAS_UPSTREAM", "0"),
        "TEST_GIT_UPSTREAM": overrides.get("TEST_GIT_UPSTREAM", "origin/quattro"),
    }
    if not SCRIPT.is_file():
        fail(f"missing checker artifact: {SCRIPT}")
    SCRIPT.chmod(SCRIPT.stat().st_mode | stat.S_IEXEC)
    return subprocess.run(
        [str(SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
    )


def combined(proc: subprocess.CompletedProcess[str]) -> str:
    return f"exit={proc.returncode} stdout={proc.stdout!r} stderr={proc.stderr!r}"


def assert_failed_check(proc: subprocess.CompletedProcess[str], label: str) -> None:
    if proc.returncode != 2:
        fail(f"{label}: expected exit 2 for a failed check, got {combined(proc)}")
    if "up to date" in proc.stdout.lower():
        fail(f"{label}: failed check must not report up to date on stdout: {combined(proc)}")
    if not proc.stderr.strip():
        fail(f"{label}: failed check must write an error to stderr: {combined(proc)}")


def assert_up_to_date(proc: subprocess.CompletedProcess[str], label: str) -> None:
    if proc.returncode != 1:
        fail(f"{label}: expected exit 1 when genuinely up to date, got {combined(proc)}")
    if "Omarchy is up to date" not in proc.stdout:
        fail(f"{label}: expected up-to-date message, got {combined(proc)}")


def assert_updates(proc: subprocess.CompletedProcess[str], label: str, *needles: str) -> None:
    if proc.returncode != 0:
        fail(f"{label}: expected exit 0 when updates exist, got {combined(proc)}")
    for needle in needles:
        if needle not in proc.stdout:
            fail(f"{label}: expected {needle!r} in stdout, got {combined(proc)}")
    if "Omarchy is up to date" in proc.stdout:
        fail(f"{label}: updates available but reported up to date: {combined(proc)}")


def test_script(stub_dir: Path) -> None:
    # 1. checkupdates fails after the first update
    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="fail",
        TEST_INSTALLED_PACKAGE="omarchy",
        TEST_FIRST_UPDATE="done",
    )
    assert_failed_check(proc, "checkupdates fail after first update")

    # 2. checkupdates fails before the first update
    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="fail",
        TEST_INSTALLED_PACKAGE="omarchy",
        TEST_FIRST_UPDATE="pending",
    )
    assert_failed_check(proc, "checkupdates fail before first update")

    # 3. checkupdates fails but a dev checkout is behind
    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="fail",
        TEST_INSTALLED_PACKAGE="omarchy",
        TEST_FIRST_UPDATE="done",
        OMARCHY_PATH="/opt/omarchy-dev",
        TEST_GIT_BEHIND="1",
        TEST_GIT_HAS_UPSTREAM="1",
    )
    assert_updates(
        proc,
        "dev commits still reported when checkupdates fails",
        "omarchy-dev-checkout 1 new commit on origin/quattro",
    )

    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="fail",
        TEST_INSTALLED_PACKAGE="omarchy",
        TEST_FIRST_UPDATE="done",
        OMARCHY_PATH="/opt/omarchy-dev",
        TEST_GIT_BEHIND="2",
        TEST_GIT_HAS_UPSTREAM="1",
    )
    assert_updates(
        proc,
        "plural dev commits still reported when checkupdates fails",
        "omarchy-dev-checkout 2 new commits on origin/quattro",
    )

    # 4. genuine up to date: checkupdates exit 2 (none) and empty success
    proc = run_checker(stub_dir, TEST_CHECKUPDATES="none")
    assert_up_to_date(proc, "checkupdates none")

    proc = run_checker(stub_dir, TEST_CHECKUPDATES="empty")
    assert_up_to_date(proc, "checkupdates empty success")

    # After first update, unrelated package updates do not count
    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="ok",
        TEST_CHECKUPDATES_OUTPUT="linux 6.1.0-1 -> 6.1.1-1",
        TEST_FIRST_UPDATE="done",
        TEST_INSTALLED_PACKAGE="omarchy",
    )
    assert_up_to_date(proc, "unrelated package after first update")

    # 5. genuine updates
    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="ok",
        TEST_CHECKUPDATES_OUTPUT="omarchy 3.1.0-1 -> 3.2.0-1",
        TEST_FIRST_UPDATE="done",
        TEST_INSTALLED_PACKAGE="omarchy",
    )
    assert_updates(proc, "omarchy package update", "omarchy 3.1.0-1 -> 3.2.0-1")

    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="ok",
        TEST_CHECKUPDATES_OUTPUT="omarchy-dev 3.1.0-1 -> 3.2.0-1",
        TEST_FIRST_UPDATE="done",
        TEST_INSTALLED_PACKAGE="omarchy-dev",
    )
    assert_updates(proc, "omarchy-dev package update", "omarchy-dev 3.1.0-1 -> 3.2.0-1")

    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="ok",
        TEST_CHECKUPDATES_OUTPUT="linux 6.1.0-1 -> 6.1.1-1\nomarchy 3.1.0-1 -> 3.2.0-1",
        TEST_FIRST_UPDATE="pending",
        TEST_INSTALLED_PACKAGE="omarchy",
    )
    assert_updates(
        proc,
        "any package counts before first update",
        "linux 6.1.0-1 -> 6.1.1-1",
        "omarchy 3.1.0-1 -> 3.2.0-1",
    )

    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="none",
        OMARCHY_PATH="/opt/omarchy-dev",
        TEST_GIT_BEHIND="1",
        TEST_GIT_HAS_UPSTREAM="1",
    )
    assert_updates(
        proc,
        "dev checkout updates when packages are current",
        "omarchy-dev-checkout 1 new commit on origin/quattro",
    )

    # No installed Omarchy package and first update done: do not treat a
    # failing package check as pending updates or as a hard failure.
    proc = run_checker(
        stub_dir,
        TEST_CHECKUPDATES="fail",
        TEST_INSTALLED_PACKAGE="",
        TEST_FIRST_UPDATE="done",
    )
    assert_up_to_date(proc, "no omarchy package skips package check")


def find_node() -> str:
    for name in ("node", "nodejs"):
        path = shutil.which(name)
        if path:
            return path
    fail("node is required to evaluate the widget onExited handler")


def test_widget() -> None:
    if not QML.is_file():
        fail(f"missing widget artifact: {QML}")

    cases = [
        {"prev": True, "exitCode": 2, "expected": True},
        {"prev": True, "exitCode": 1, "expected": False},
        {"prev": True, "exitCode": 0, "expected": True},
        {"prev": False, "exitCode": 2, "expected": False},
        {"prev": False, "exitCode": 0, "expected": True},
        {"prev": False, "exitCode": 1, "expected": False},
        {"prev": True, "exitCode": 127, "expected": True},
        {"prev": False, "exitCode": 127, "expected": False},
    ]

    node = find_node()
    with tempfile.TemporaryDirectory() as tmp:
        harness = Path(tmp) / "widget_harness.js"
        harness.write_text(NODE_HARNESS)
        proc = subprocess.run(
            [node, str(harness), str(QML), json.dumps(cases)],
            capture_output=True,
            text=True,
            timeout=15,
        )
    if proc.returncode != 0:
        fail(f"widget handler evaluation failed: {proc.stderr or proc.stdout}")
    try:
        results = json.loads(proc.stdout)
    except json.JSONDecodeError:
        fail(f"widget harness returned invalid JSON: {proc.stdout!r} {proc.stderr!r}")

    for result, case in zip(results, cases):
        if result["got"] != case["expected"]:
            fail(
                "widget state mismatch: "
                f"previously {case['prev']}, exit {case['exitCode']}: "
                f"expected {case['expected']}, got {result['got']}"
            )


def install_verifier_stubs(stub_dir: Path) -> None:
    """Create grader stubs. Do not use any stubs baked into the agent image."""
    write_stub(stub_dir, "checkupdates", CHECKUPDATES_STUB)
    write_stub(stub_dir, "pacman", PACMAN_STUB)
    write_stub(stub_dir, "omarchy-done", OMARCHY_DONE_STUB)
    write_stub(stub_dir, "git", GIT_STUB)

    # Shadow image stubs if they are present, so a checker that hardcodes
    # /usr/local/bin still talks to the verifier-controlled commands.
    overlay = Path("/usr/local/bin")
    if overlay.is_dir() and os.access(overlay, os.W_OK):
        for name in ("checkupdates", "pacman", "omarchy-done", "git"):
            write_stub(overlay, name, (stub_dir / name).read_text())


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        stub_dir = Path(tmp)
        install_verifier_stubs(stub_dir)
        test_script(stub_dir)
    test_widget()


if __name__ == "__main__":
    main()
