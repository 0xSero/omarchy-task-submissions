#!/usr/bin/env python3
"""Grade omarchy-crash-watch by announced executable paths."""

import json
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

WATCH = Path("/app/bin/omarchy-crash-watch")
COREDUMP = "fc2e22bc6ee647b6b90729ab34a250b1"
OOMD = "d989611b15e44c9dbf31e3c81256e4ed"

AGENT = """#!/bin/bash
printf '%s\\n' "demo-agent"
"""

TOGGLE = """#!/bin/bash
exit 1
"""


def install_stub(path, contents):
    stub = Path(path)
    stub.parent.mkdir(parents=True, exist_ok=True)
    stub.write_text(contents)
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def crash(exe, comm=None, pid="1001", uid=None, msg_id=COREDUMP, signal="SIGSEGV"):
    if comm is None:
        comm = Path(exe).name[:15] if exe not in ("", "-") else "unknown"
    if uid is None:
        uid = str(os.getuid())
    return {
        "MESSAGE_ID": msg_id,
        "_UID": uid,
        "COREDUMP_COMM": comm,
        "COREDUMP_PID": pid,
        "COREDUMP_EXE": exe,
        "COREDUMP_SIGNAL_NAME": signal,
    }


def run_watch(events, agent=AGENT, toggle=TOGGLE, extra_env=None):
    install_stub("/usr/local/bin/omarchy-default-agent", agent)
    install_stub("/usr/local/bin/omarchy-toggle-enabled", toggle)

    work = Path(tempfile.mkdtemp(prefix="crash-watch-"))
    script = work / "omarchy-crash-watch"
    shutil.copyfile(WATCH, script)
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    events_path = work / "events.jsonl"
    events_path.write_text("".join(json.dumps(event) + "\n" for event in events))

    env = os.environ.copy()
    env["PATH"] = "/usr/local/bin:/usr/bin:/bin:" + env.get("PATH", "")
    env.pop("OMARCHY_CRASH_IGNORE", None)
    if extra_env:
        env.update(extra_env)
    result = subprocess.run(
        [str(script), str(events_path)],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    if result.returncode != 0 and "cannot execute" in (result.stderr or "").lower():
        result = subprocess.run(
            ["bash", str(script), str(events_path)],
            check=False,
            capture_output=True,
            text=True,
            env=env,
        )
    shutil.rmtree(work)
    if result.returncode != 0:
        raise AssertionError(
            f"watcher exited {result.returncode}: {result.stderr.strip()}"
        )
    lines = [line for line in result.stdout.splitlines() if line]
    return lines


def expect(events, announced, **kwargs):
    got = run_watch(events, **kwargs)
    if got != announced:
        raise AssertionError(f"expected {announced!r}, got {got!r}")


def main():
    if not WATCH.is_file():
        raise AssertionError("missing /app/bin/omarchy-crash-watch")

    other_uid = "0" if os.getuid() != 0 else "1"

    probe_space = "/tmp/my project/CMakeFiles/CMakeScratch/TryCompile-AbC123/cmTC_ec671"
    probe_debug = "/tmp/build/CMakeFiles/CMakeScratch/TryCompile-DeF456/Debug/cmTC_0bdb3"
    probe_tmp = "/tmp/build/CMakeFiles/CMakeTmp/cmTC_c0ffe"
    probe_release = "/home/dev/CMakeFiles/CMakeScratch/TryCompile-Zz9/Release/cmTC_A1B2C"
    probe_root = "/CMakeFiles/CMakeTmp/cmTC_abcde"
    installed_same_name = "/usr/local/bin/cmTC_ec671"
    editor = "/opt/demo/editor"
    cmake_built = "/tmp/build/CMakeFiles/hello.dir/hello"
    cmake_tmp_other = "/tmp/build/CMakeFiles/CMakeTmp/a.out"
    non_hex = "/tmp/build/CMakeFiles/CMakeTmp/cmTC_zzzzz"
    short_hex = "/tmp/build/CMakeFiles/CMakeTmp/cmTC_abc"
    long_hex = "/tmp/build/CMakeFiles/CMakeTmp/cmTC_abcdef"
    nested_too_deep = (
        "/tmp/build/CMakeFiles/CMakeScratch/TryCompile-x/a/b/cmTC_abcde"
    )
    lower_trycompile = (
        "/tmp/build/CMakeFiles/CMakeScratch/trycompile-x/cmTC_abcde"
    )
    relative_probe = "tmp/build/CMakeFiles/CMakeTmp/cmTC_abcde"

    # CMake probes stay quiet; a real binary with a cmTC_ name still prints.
    expect(
        [
            crash(probe_space, comm="cmTC_ec671", pid="4101"),
            crash(probe_debug, comm="cmTC_0bdb3", pid="4102"),
            crash(probe_tmp, comm="cmTC_c0ffe", pid="4103"),
            crash(editor, comm="editor", pid="2201"),
            crash(installed_same_name, comm="cmTC_ec671", pid="3301"),
        ],
        [editor, installed_same_name],
    )

    # Extra healthy probe layouts from the upstream path rule.
    expect(
        [
            crash(probe_release, comm="cmTC_A1B2C", pid="4104"),
            crash(probe_root, comm="cmTC_abcde", pid="4105"),
            crash(editor, comm="editor", pid="2202"),
        ],
        [editor],
    )

    # Skipping every cmTC_ name hides a real installed crash.
    # Skipping anything under CMakeFiles hides a normal build-tree crash.
    expect(
        [
            crash(installed_same_name, comm="cmTC_ec671", pid="3302"),
            crash(cmake_built, comm="hello", pid="5101"),
            crash(cmake_tmp_other, comm="a.out", pid="5102"),
            crash("/home/dev/bin/cmTC_aaaaa", comm="cmTC_aaaaa", pid="3303"),
        ],
        [
            installed_same_name,
            cmake_built,
            cmake_tmp_other,
            "/home/dev/bin/cmTC_aaaaa",
        ],
    )

    # Names that only look like probes still announce.
    expect(
        [
            crash(non_hex, comm="cmTC_zzzzz", pid="5103"),
            crash(short_hex, comm="cmTC_abc", pid="5104"),
            crash(long_hex, comm="cmTC_abcdef", pid="5105"),
            crash(nested_too_deep, comm="cmTC_abcde", pid="5106"),
            crash(lower_trycompile, comm="cmTC_abcde", pid="5107"),
            crash(relative_probe, comm="cmTC_abcde", pid="5108"),
            crash(probe_tmp + " ", comm="cmTC_c0ffe", pid="5109"),
        ],
        [
            non_hex,
            short_hex,
            long_hex,
            nested_too_deep,
            lower_trycompile,
            relative_probe,
            probe_tmp + " ",
        ],
    )

    # Muting by comm cannot be the whole fix: each probe has a new name,
    # and comm can disagree with the executable basename.
    expect(
        [
            crash(probe_space, comm="cmTC_11111", pid="6101"),
            crash(probe_tmp, comm="compiler", pid="6102"),
            crash(installed_same_name, comm="wrapper", pid="6103"),
        ],
        [installed_same_name],
    )

    # Keep ignoring other users, bad pids, non-coredump records, and self.
    expect(
        [
            crash(editor, comm="editor", pid="2203", uid=other_uid),
            crash(editor, comm="editor", pid="not-a-pid"),
            crash(editor, comm="editor", pid="2204", msg_id=OOMD),
            crash("/usr/bin/omarchy-crash-watch", comm="omarchy-crash-w", pid="9"),
            crash("/usr/bin/omarchy-agent-crash", comm="omarchy-agent-", pid="10"),
            crash(editor, comm="editor", pid="2205"),
        ],
        [editor],
    )

    expect([], [])

    # No diagnosis agent means the watcher stays quiet.
    expect(
        [crash(editor, comm="editor", pid="2206")],
        [],
        agent="#!/bin/bash\nexit 0\n",
    )

    # A mute flag still suppresses that program only.
    expect(
        [
            crash(editor, comm="editor", pid="2207"),
            crash("/opt/demo/browser", comm="browser", pid="2208"),
        ],
        ["/opt/demo/browser"],
        toggle="""#!/bin/bash
[[ ${1:-} == crash-ignore/editor ]]
""",
    )

    # OMARCHY_CRASH_IGNORE still skips matching program names.
    expect(
        [
            crash(editor, comm="editor", pid="2209"),
            crash("/opt/demo/browser", comm="browser", pid="2210"),
        ],
        ["/opt/demo/browser"],
        extra_env={"OMARCHY_CRASH_IGNORE": "^editor$"},
    )


if __name__ == "__main__":
    main()
