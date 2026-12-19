#!/usr/bin/env python3
"""Behavioral verifier for the Taildrop UTF-8 filename-budget task."""
from __future__ import annotations

import grp
import os
import pwd
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path("/app")
SCRIPT = APP / "bin/omarchy-tailscale-receive"


class Failure(AssertionError):
    pass


def require(cond, msg):
    if not cond:
        raise Failure(msg)


def unprivileged_ids():
    try:
        uid = pwd.getpwnam("nobody").pw_uid
    except KeyError:
        uid = 65534
    try:
        gid = grp.getgrnam("nogroup").gr_gid
    except KeyError:
        gid = 65534
    return uid, gid


UID, GID = unprivileged_ids()


def validate_candidate_artifact():
    """Reject symlinks and non-regular files anywhere from /app to the artifact."""
    current = Path("/")
    for part in SCRIPT.parts[1:]:
        current = current / part
        try:
            st = os.lstat(current)
        except OSError as exc:
            raise Failure(f"missing required artifact: {current} ({exc})") from exc
        require(not stat.S_ISLNK(st.st_mode), f"symlinked candidate path rejected: {current}")
        if current == SCRIPT:
            require(stat.S_ISREG(st.st_mode), f"candidate artifact must be a regular file: {current}")
        else:
            require(stat.S_ISDIR(st.st_mode), f"candidate path component must be a directory: {current}")
    return os.lstat(SCRIPT)


def stage_candidate(verifier_dir):
    """Copy the candidate script into root-owned read-only staging via O_NOFOLLOW."""
    fd = os.open(SCRIPT, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode), "candidate artifact is not a regular file")
        chunks = []
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            chunks.append(chunk)
        data = b"".join(chunks)
    finally:
        os.close(fd)

    staged = verifier_dir / "omarchy-tailscale-receive"
    out_fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o755)
    try:
        view = memoryview(data)
        while view:
            written = os.write(out_fd, view)
            view = view[written:]
    finally:
        os.close(out_fd)
    os.chown(staged, 0, 0)
    os.chmod(staged, 0o755)
    return staged


def grant_case(case):
    """Give the unprivileged candidate ownership of its working case directory."""
    os.chown(case, UID, GID)
    os.chmod(case, 0o755)
    for root, dirs, files in os.walk(case, topdown=True, followlinks=False):
        for name in dirs + files:
            path = Path(root) / name
            os.lchown(path, UID, GID)
            st = os.lstat(path)
            if stat.S_ISLNK(st.st_mode):
                continue
            os.chmod(path, 0o755 if stat.S_ISDIR(st.st_mode) else 0o644)


def main():
    validate_candidate_artifact()

    with tempfile.TemporaryDirectory(prefix="omarchy-taildrop-", dir="/tmp") as td:
        tmp = Path(td)
        os.chown(tmp, 0, 0)
        os.chmod(tmp, 0o755)

        verifier_dir = tmp / "verifier"
        verifier_dir.mkdir()
        os.chown(verifier_dir, 0, 0)
        os.chmod(verifier_dir, 0o755)
        staged_script = stage_candidate(verifier_dir)

        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        os.chown(bin_dir, 0, 0)
        os.chmod(bin_dir, 0o755)

        stubs = {
            "tailscale": "#!/bin/bash\nexit \"${TAILDROP_EXIT:-0}\"\n",
            "omarchy-i18n": '''#!/bin/bash
case "${1:-}" in
  tailscale.received) printf 'Received %s\\n' "${2:-}" ;;
  tailscale.savedTo) printf 'Saved to %s\\n' "${2:-}" ;;
  *) printf '%s\\n' "$*" ;;
esac
''',
            "omarchy-notification-send": '''#!/bin/bash
printf '%s\\0' "$@" >> "${NOTIFY_LOG:-/dev/null}"
exit 0
''',
            "xdg-open": "#!/bin/bash\nexit 0\n",
            "ln": '''#!/bin/bash
last=${@: -1}
base=${last##*/}
if [[ -n "${FAIL_LN_NAME:-}" && "$base" == "$FAIL_LN_NAME" ]]; then
  echo "ln: simulated link failure for $base" >&2
  exit 1
fi
exec /usr/bin/ln "$@"
''',
        }
        for name, body in stubs.items():
            p = bin_dir / name
            p.write_text(body)
            os.chown(p, 0, 0)
            p.chmod(0o755)

        state = {"dirname": None}

        def reset():
            if state["dirname"] is not None:
                shutil.rmtree(state["dirname"], ignore_errors=True)
            case = tmp / f"case{len(list(tmp.glob('case*')))}"
            case.mkdir()
            os.chown(case, UID, GID)
            os.chmod(case, 0o755)
            state["dirname"] = case
            dest = case / "dest"
            dest.mkdir()
            os.chown(dest, UID, GID)
            os.chmod(dest, 0o755)
            staging = dest / ".omarchy-taildrop"
            staging.mkdir()
            os.chown(staging, UID, GID)
            os.chmod(staging, 0o755)
            notify = case / "notify.log"
            notify.write_bytes(b"")
            os.chown(notify, UID, GID)
            os.chmod(notify, 0o644)
            return case, dest

        def stage(dest, name, content=b"payload"):
            p = dest / ".omarchy-taildrop" / name
            p.write_bytes(content)
            os.chown(p, UID, GID)
            os.chmod(p, 0o644)
            return p

        def run(dest, case, env_extra=None):
            grant_case(case)
            env = {
                "HOME": str(case),
                "XDG_DOWNLOAD_DIR": str(dest),
                "NOTIFY_LOG": str(case / "notify.log"),
                "PATH": f"{bin_dir}:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "LC_ALL": "C.UTF-8",
                "LANG": "C.UTF-8",
            }
            env.update(env_extra or {})
            return subprocess.run(
                ["/bin/bash", str(staged_script), "--once", str(dest)],
                cwd="/tmp",
                env=env,
                text=True,
                capture_output=True,
                timeout=20,
                user=UID,
                group=GID,
                extra_groups=[],
            )

        def notify_args(case):
            raw = (case / "notify.log").read_bytes()
            return [x.decode("utf-8", "surrogateescape") for x in raw.split(b"\0") if x]

        # Healthy no-collision delivery, including UTF-8 and spaces in the name.
        case, dest = reset()
        name = "café 日本語 notes.txt"
        payload = b"hello unicode\n"
        staged = stage(dest, name, payload)
        proc = run(dest, case)
        require(proc.returncode == 0, f"healthy receive failed: {proc.stdout}\n{proc.stderr}")
        require((dest / name).is_file(), "no-collision name was not preserved exactly")
        require((dest / name).read_bytes() == payload, "delivered content changed")
        require(not staged.exists(), "staged file remained after delivery")
        args = notify_args(case)
        require(str(dest / name) in args, f"notification did not use delivered path: {args!r}")
        require("--image" not in args, "text file notification unexpectedly used --image")
        require("--exec" in args and "xdg-open" in args, f"missing notification exec/open args: {args!r}")

        # Image notification preserves --image with actual path.
        case, dest = reset()
        stage(dest, "photo.png", b"pngbytes")
        proc = run(dest, case)
        require(proc.returncode == 0 and (dest / "photo.png").is_file(), "image delivery failed")
        args = notify_args(case)
        require("--image" in args and str(dest / "photo.png") in args, f"image notification missing args: {args!r}")

        # Near-limit multibyte UTF-8 filename with collisions at -1..-9 forces
        # shortening that removes -10. The result must fit bytes and stay UTF-8.
        case, dest = reset()
        base_utf8 = "界" * 83  # 249 bytes in UTF-8
        original = base_utf8 + ".png"  # 253 bytes
        existing = {original: b"existing-original"}
        for i in range(1, 10):
            existing[f"{base_utf8}-{i}.png"] = f"existing-{i}".encode()
        for name0, content in existing.items():
            (dest / name0).write_bytes(content)
        stage(dest, original, b"payload-utf8")
        proc = run(dest, case)
        require(proc.returncode == 0, f"utf8 collision receive failed: {proc.stdout}\n{proc.stderr}")
        new_entries = [
            p for p in dest.iterdir() if p.is_file() and p.name not in existing and p.name != ".omarchy-taildrop"
        ]
        require(len(new_entries) == 1, f"expected exactly one collapsed delivery, found {[p.name for p in new_entries]}")
        delivered = new_entries[0]
        dname_bytes = os.fsencode(delivered.name)
        require(len(dname_bytes) <= 255, f"delivered name exceeds NAME_MAX: {len(dname_bytes)} bytes")
        try:
            delivered.name.encode("utf-8").decode("utf-8")
        except UnicodeError as exc:
            raise Failure(f"delivered name is not valid UTF-8: {exc}")
        require(delivered.name.endswith(".png"), f"delivered name lost extension: {delivered.name!r}")
        require(delivered.read_bytes() == b"payload-utf8", "delivered content changed")
        for name0, content in existing.items():
            require((dest / name0).read_bytes() == content, f"existing file {name0!r} was overwritten")
        require(not (dest / ".omarchy-taildrop" / original).exists(), "staged UTF-8 file remained after delivery")
        args = notify_args(case)
        require(str(delivered) in args, f"notification path mismatch for shortened name: {args!r}")

        # ASCII near-limit collision also budgets suffix + extension.
        case, dest = reset()
        ascii_stem = "a" * 251
        ascii_orig = ascii_stem + ".txt"  # 255 bytes
        (dest / ascii_orig).write_bytes(b"old-ascii")
        stage(dest, ascii_orig, b"new-ascii")
        proc = run(dest, case)
        require(proc.returncode == 0, "ASCII near-limit delivery failed")
        require((dest / ascii_orig).read_bytes() == b"old-ascii", "existing ASCII file overwritten")
        new_ascii = [p for p in dest.iterdir() if p.is_file() and p.name != ascii_orig and p.name != ".omarchy-taildrop"]
        require(len(new_ascii) == 1, "ASCII collision did not deliver exactly one file")
        require(len(os.fsencode(new_ascii[0].name)) <= 255, "ASCII result exceeds NAME_MAX")
        require(new_ascii[0].name.endswith(".txt"), "ASCII result lost extension")
        require(new_ascii[0].read_bytes() == b"new-ascii", "ASCII content changed")

        # Longer extension still gets budgeted without exceeding NAME_MAX.
        case, dest = reset()
        long_stem = "b" * 240
        long_orig = long_stem + ".longext"  # 248 bytes
        (dest / long_orig).write_bytes(b"old-longext")
        stage(dest, long_orig, b"new-longext")
        proc = run(dest, case)
        require(proc.returncode == 0, "long-extension delivery failed")
        new_long = [p for p in dest.iterdir() if p.is_file() and p.name != long_orig and p.name != ".omarchy-taildrop"]
        require(len(new_long) == 1 and new_long[0].read_bytes() == b"new-longext", "long-extension delivery failed")
        require(len(os.fsencode(new_long[0].name)) <= 255 and new_long[0].name.endswith(".longext"), "long-extension name invalid")

        # Broken symlink collision is treated as taken, not overwritten.
        case, dest = reset()
        link_name = "link.png"
        os.symlink("/nonexistent-taildrop-target", dest / link_name)
        stage(dest, link_name, b"behind-symlink")
        proc = run(dest, case)
        require(proc.returncode == 0, "broken-symlink delivery failed")
        require((dest / link_name).is_symlink(), "broken symlink candidate was overwritten")
        require(os.readlink(dest / link_name) == "/nonexistent-taildrop-target", "broken symlink target changed")
        new_link = [p for p in dest.iterdir() if p.is_file() and p.name != link_name and p.name != ".omarchy-taildrop"]
        require(len(new_link) == 1 and new_link[0].name != link_name, "broken symlink collision was not delivered under another name")
        require(new_link[0].read_bytes() == b"behind-symlink", "broken-symlink payload changed")

        # A real link failure must keep the staged file and surface stderr.
        case, dest = reset()
        blocked = "blocked.txt"
        staged = stage(dest, blocked, b"keep-me")
        proc = run(dest, case, env_extra={"FAIL_LN_NAME": blocked})
        require(staged.exists() and staged.read_bytes() == b"keep-me", "link failure lost the staged file")
        require(not (dest / blocked).exists(), "link failure reported success")
        stderr = proc.stderr.strip()
        require(bool(stderr), "link failure was not logged to stderr")
        require(
            any(word in stderr.lower() for word in ("link", "claim", "fail", "error", "unable")),
            f"link failure stderr was not useful: {stderr!r}",
        )

        print("taildrop-utf8-collision: all checks passed")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - verifier must turn any failure into reward 0
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
