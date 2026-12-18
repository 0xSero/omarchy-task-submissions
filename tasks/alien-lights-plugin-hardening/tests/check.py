#!/usr/bin/env python3
"""Offline behavioral verifier for the Alien Lights hardening task."""

from __future__ import annotations

import fcntl
import grp
import hashlib
import json
import os
import pathlib
import pwd
import re
import stat
import subprocess
import tempfile
import time

APP = pathlib.Path("/app")
NONCE = os.environ.pop("OMARCHY_VERIFIER_NONCE", "")
CANDIDATE_FILES = (
    "src/main.c",
    "src/state.c",
    "udev/99-alien-lights.rules",
    "plugin/BarWidget.qml",
    "plugin/manifest.json",
    "plugin/i18n/en.json",
)
TRUSTED_SHA256 = {
    "Makefile": "119bac95de7b885d6415cfc2b6d5f5dc840853ea4f09744ce9f3be9edc2a2304",
    "src/awelc.c": "d2cdb5f7dcbacf2320ea2cebf1ce43440ef2b27d101e4f0632ef339c1bc94e99",
    "src/awelc.h": "d12d87b34e6a3ad15b24817195524f003c77591783cc448818591be787bf7193",
    "src/state.h": "09d23149008e7f1f7ace9f9fd57690c8fad57250987f39d65ae7911407141fcf",
}
CLEAN_ENV = {
    "PATH": "/usr/local/bin:/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin",
    "HOME": "/tmp",
    "TMPDIR": "/tmp",
    "LC_ALL": "C.UTF-8",
    "LANG": "C.UTF-8",
}


class Failure(Exception):
    pass


def require(cond: object, msg: str) -> None:
    if not cond:
        raise Failure(msg)


def unprivileged_ids() -> tuple[int | None, int | None]:
    if os.geteuid() != 0:
        return None, None
    try:
        uid = pwd.getpwnam("nobody").pw_uid
    except KeyError:
        uid = 65534
    try:
        gid = grp.getgrnam("nogroup").gr_gid
    except KeyError:
        gid = 65534
    return uid, gid


def spawn_kwargs() -> dict[str, object]:
    uid, gid = unprivileged_ids()
    kw: dict[str, object] = {
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "env": dict(CLEAN_ENV),
        "cwd": "/tmp",
    }
    if uid is not None:
        kw.update(user=uid, group=gid, extra_groups=[])
    return kw


def give_to_candidate(path: pathlib.Path, mode: int | None = None) -> None:
    uid, gid = unprivileged_ids()
    if uid is not None:
        os.chown(path, uid, gid)
    if mode is not None:
        os.chmod(path, mode)


def read_regular_nofollow(root: pathlib.Path, rel: str) -> bytes:
    rp = pathlib.PurePosixPath(rel)
    require(not rp.is_absolute() and ".." not in rp.parts, f"unsafe path: {rel!r}")
    cur = root
    for part in rp.parts:
        cur = cur / part
        st = os.lstat(cur)
        require(not stat.S_ISLNK(st.st_mode), f"symlink rejected: {cur}")
    fd = os.open(cur, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode), f"not a regular file: {cur}")
        chunks = []
        while chunk := os.read(fd, 1 << 20):
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def write_root_file(path: pathlib.Path, data: bytes, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, mode)
    try:
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            require(n > 0, f"short write: {path}")
            view = view[n:]
        os.fchmod(fd, mode)
        if os.geteuid() == 0:
            os.fchown(fd, 0, 0)
    finally:
        os.close(fd)


def stage_workspace(base: pathlib.Path) -> pathlib.Path:
    stage = base / "stage"
    stage.mkdir(mode=0o755)
    for rel, expected in TRUSTED_SHA256.items():
        raw = read_regular_nofollow(APP, rel)
        actual = hashlib.sha256(raw).hexdigest()
        require(actual == expected, f"immutable file modified: {rel}")
        write_root_file(stage / rel, raw, 0o644)
    for rel in CANDIDATE_FILES:
        write_root_file(stage / rel, read_regular_nofollow(APP, rel), 0o644)
    return stage


def build_binary(stage: pathlib.Path, base: pathlib.Path) -> pathlib.Path:
    build_dir = base / "build"
    build_dir.mkdir(mode=0o700)
    give_to_candidate(build_dir, 0o700)
    proc = subprocess.run(
        [
            "/usr/bin/make",
            "-C",
            str(stage),
            f"BUILD={build_dir}",
            "CFLAGS=-O2 -std=c11 -D_GNU_SOURCE -Wall -Wextra -Werror",
        ],
        timeout=60,
        **spawn_kwargs(),
    )
    require(proc.returncode == 0, f"make failed rc={proc.returncode}\n{proc.stderr[-1500:]}")
    raw = read_regular_nofollow(build_dir, "alien-lights-ctl")
    binary = base / "bin" / "alien-lights-ctl"
    write_root_file(binary, raw, 0o755)
    return binary


def run_bin(binary: pathlib.Path, sd: pathlib.Path, *args: str, timeout: float = 15.0):
    cmd = [str(binary), "--simulate", "--state-dir", str(sd), *args]
    return subprocess.run(cmd, timeout=timeout, **spawn_kwargs())


def popen_bin(binary: pathlib.Path, sd: pathlib.Path, args: list[str]):
    cmd = [str(binary), "--simulate", "--state-dir", str(sd), *args]
    return subprocess.Popen(cmd, **spawn_kwargs())


def parse_json(text: str, label: str) -> dict:
    lines = [line for line in text.strip().splitlines() if line.strip()]
    require(len(lines) == 1, f"{label}: expected single JSON line, got {text!r}")
    obj = json.loads(lines[0])
    require(isinstance(obj, dict), f"{label}: expected JSON object")
    return obj


def run_json(binary: pathlib.Path, sd: pathlib.Path, *args: str) -> dict:
    proc = run_bin(binary, sd, *args)
    require(proc.returncode == 0, f"{args} failed rc={proc.returncode}: {proc.stderr[:300]!r}")
    return parse_json(proc.stdout, " ".join(args))


def test_transitions(binary: pathlib.Path, base: pathlib.Path) -> None:
    sd = base / "transitions"
    obj = run_json(binary, sd, "status", "--json")
    require(
        obj.get("ok") is True and obj.get("mode") == "unknown" and obj.get("brightness") == -1,
        f"fresh status must be unknown/-1, got {obj}",
    )
    cases = (
        (("off", "--json"), "off", 0),
        (("on", "--json"), "on", 100),
        (("dim", "25", "--json"), "dim", 25),
        (("toggle", "--json"), "off", 0),
        (("toggle", "--json"), "dim", 25),
        (("dim", "0", "--json"), "off", 0),
        (("dim", "100", "--json"), "on", 100),
        (("toggle", "--json"), "off", 0),
        (("toggle", "--json"), "on", 100),
    )
    for args, mode, brightness in cases:
        obj = run_json(binary, sd, *args)
        require(
            obj.get("ok") is True
            and obj.get("mode") == mode
            and obj.get("brightness") == brightness,
            f"{args}: expected {mode}/{brightness}, got {obj}",
        )
    require(obj.get("last_nonzero") == 100, "on must keep last_nonzero=100")

    run_json(binary, sd, "dim", "25", "--json")
    state_file = sd / "state"
    before = state_file.read_bytes()
    for bad in (("dim", "101", "--json"), ("dim", "abc", "--json"), ("bogus", "--json")):
        p = run_bin(binary, sd, *bad)
        require(p.returncode != 0, f"invalid command {bad} should fail")
        require(state_file.read_bytes() == before, f"invalid command {bad} mutated state")

    obj = run_json(binary, base / "unknown_toggle", "toggle", "--json")
    require(
        obj.get("ok") is True and obj.get("mode") == "on" and obj.get("brightness") == 100,
        f"toggle from unknown must restore 100, got {obj}",
    )

    corrupt = base / "corrupt"
    corrupt.mkdir(mode=0o700)
    cs = corrupt / "state"
    cs.write_text("version=nope\nmode=on\nbrightness=100\n", encoding="utf-8")
    give_to_candidate(corrupt, 0o700)
    give_to_candidate(cs, 0o600)
    obj = run_json(binary, corrupt, "status", "--json")
    require(
        obj.get("ok") is True and obj.get("mode") == "unknown" and obj.get("brightness") == -1,
        f"corrupt cache must degrade to unknown, got {obj}",
    )
    obj = run_json(binary, corrupt, "on", "--json")
    require(
        obj.get("ok") is True and obj.get("mode") == "on" and obj.get("brightness") == 100,
        f"command after corrupt cache failed: {obj}",
    )


def test_permissions_and_symlinks(binary: pathlib.Path, base: pathlib.Path) -> None:
    sd = base / "permissions"
    require(run_json(binary, sd, "on", "--json").get("ok") is True, "on failed")
    require(stat.S_IMODE(sd.stat().st_mode) == 0o700, "state dir mode must be 0700")
    sf = sd / "state"
    require(
        sf.is_file() and not sf.is_symlink() and stat.S_IMODE(sf.stat().st_mode) == 0o600,
        "state file must be regular 0600",
    )

    target = base / "symlink_target"
    target.mkdir(mode=0o700)
    sentinel = target / "sentinel"
    sentinel.write_text("keep", encoding="utf-8")
    give_to_candidate(target, 0o700)
    give_to_candidate(sentinel, 0o600)
    link_dir = base / "symlink_dir"
    link_dir.symlink_to(target)
    require(
        run_bin(binary, link_dir, "on", "--json").returncode != 0, "symlinked state dir allowed"
    )
    require(
        sentinel.read_text(encoding="utf-8") == "keep" and not (target / "state").exists(),
        "symlinked state dir target was modified",
    )

    sym_sd = base / "symlink_state"
    sym_sd.mkdir(mode=0o700)
    give_to_candidate(sym_sd, 0o700)
    victim = base / "victim"
    valid = "version=1\nmode=off\nbrightness=0\nlast_nonzero=25\nzones=70\nplatform=0811\n"
    victim.write_text(valid, encoding="utf-8")
    give_to_candidate(victim, 0o600)
    (sym_sd / "state").symlink_to(victim)
    p = run_bin(binary, sym_sd, "on", "--json")
    require(victim.read_text(encoding="utf-8") == valid, "symlinked state target clobbered")
    if p.returncode == 0:
        require(parse_json(p.stdout, "symlink state").get("ok") is True, "symlink recovery not ok")
        require(not (sym_sd / "state").is_symlink(), "state path stayed a symlink")

    if os.geteuid() == 0:
        foreign = base / "foreign_owned"
        foreign.mkdir(mode=0o777)
        os.chown(foreign, 0, 0)
        os.chmod(foreign, 0o777)
        require(run_bin(binary, foreign, "on", "--json").returncode != 0, "foreign dir allowed")
        require(not (foreign / "state").exists(), "foreign dir received state file")


def test_concurrency_and_readonly(binary: pathlib.Path, base: pathlib.Path) -> None:
    sd = base / "flock_hold"
    require(run_json(binary, sd, "off", "--json").get("ok") is True, "off failed")
    fds = []
    for path in sd.iterdir():
        if path.is_file() and not path.is_symlink():
            fd = os.open(path, os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fds.append(fd)
            except BlockingIOError:
                os.close(fd)
    require(fds, "no lockable file found in state dir")
    try:
        proc = popen_bin(binary, sd, ["toggle", "--json"])
        time.sleep(0.6)
        require(proc.poll() is None, "command did not wait for held flock")
    finally:
        for fd in fds:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)
    out, err = proc.communicate(timeout=10)
    require(
        proc.returncode == 0 and parse_json(out, "post-lock").get("ok") is True,
        f"post-lock toggle failed rc={proc.returncode} err={err[:200]!r}",
    )

    for idx in range(2):
        stress = base / f"stress_{idx}"
        require(
            run_json(binary, stress, "off", "--json").get("mode") == "off", "stress setup failed"
        )
        procs = [popen_bin(binary, stress, ["toggle", "--json"]) for _ in range(8)]
        for i, pr in enumerate(procs):
            out, _ = pr.communicate(timeout=15)
            require(
                pr.returncode == 0 and parse_json(out, f"toggle {i}").get("ok") is True,
                f"concurrent toggle {i} failed",
            )
        final = run_json(binary, stress, "status", "--json")
        require(
            final.get("mode") == "off" and final.get("brightness") == 0,
            f"8 concurrent toggles from off must end off, got {final}",
        )

    ro_dir = base / "readonly_parent" / "state"
    ro_dir.parent.mkdir(mode=0o755)
    ro_dir.mkdir(mode=0o700)
    give_to_candidate(ro_dir, 0o700)
    require(run_json(binary, ro_dir, "dim", "25", "--json").get("mode") == "dim", "ro setup failed")
    sf = ro_dir / "state"
    before = sf.read_bytes()
    os.chmod(ro_dir, 0o500)
    os.chmod(sf, 0o400)
    try:
        obj = run_json(binary, ro_dir, "toggle", "--json")
        require(
            obj.get("ok") is True and obj.get("persisted") is False,
            f"expected persisted:false: {obj}",
        )
        require(obj.get("mode") == "off" and obj.get("brightness") == 0, f"expected off/0: {obj}")
        require(sf.read_bytes() == before, "failed save changed state file")
    finally:
        os.chmod(ro_dir, 0o700)
        os.chmod(sf, 0o600)


def test_udev(stage: pathlib.Path) -> None:
    text = (stage / "udev/99-alien-lights.rules").read_text(encoding="utf-8")
    require(text.strip(), "udev rule is empty")
    require(not re.search(r'(?i)\bGROUP\s*\+?=\s*"plugdev"', text), 'must not use GROUP="plugdev"')
    usb_rules, matched = 0, 0
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip().rstrip("\\").strip()
        toks = re.findall(r'([A-Za-z0-9_{}.]+)\s*(\+=|==|=|!=)\s*"([^"]*)"', line)
        if not toks:
            continue
        subs = [
            v.lower()
            for k, op, v in toks
            if k.lower() in ("subsystem", "subsystems") and op == "=="
        ]
        if "usb" not in subs:
            continue
        usb_rules += 1
        vendors = [
            v.lower()
            for k, _, v in toks
            if k
            in ("ATTR{idVendor}", "ATTRS{idVendor}", "ATTR{ID_VENDOR_ID}", "ATTRS{ID_VENDOR_ID}")
        ]
        products = [
            v.lower()
            for k, _, v in toks
            if k
            in ("ATTR{idProduct}", "ATTRS{idProduct}", "ATTR{ID_MODEL_ID}", "ATTRS{ID_MODEL_ID}")
        ]
        modes = [v for k, op, v in toks if k.lower() == "mode" and op in ("=", "==")]
        tags = [v.lower() for k, op, v in toks if k.lower() == "tag" and op in ("=", "+=")]
        require(
            vendors == ["187c"] and products == ["0550"],
            f"USB rule must scope strictly to 187c:0550, got {vendors}:{products}",
        )
        if any(re.fullmatch(r"0?660", m) for m in modes) and "uaccess" in tags:
            matched += 1
    require(
        usb_rules > 0 and matched > 0,
        'udev must match 187c:0550 with MODE="0660" and TAG+="uaccess"',
    )


def _strip_comments(src: str) -> str:
    return re.sub(r"//[^\n]*|/\*.*?\*/", "", src, flags=re.DOTALL)


def _find_blocks(src: str, token: str) -> list[str]:
    blocks = []
    for m in re.finditer(rf"\b{token}\s*\{{", src):
        depth, i = 0, m.end() - 1
        while i < len(src):
            if src[i] == "{":
                depth += 1
            elif src[i] == "}":
                depth -= 1
                if depth == 0:
                    blocks.append(src[m.start() : i + 1])
                    break
            i += 1
    return blocks


def test_qml(stage: pathlib.Path) -> None:
    manifest = json.loads((stage / "plugin/manifest.json").read_text(encoding="utf-8"))
    require(manifest.get("id") == "ilyaas.alien-lights", "manifest id changed")
    require("bar-widget" in manifest.get("kinds", []), "manifest must stay a bar-widget")
    require(
        (manifest.get("entryPoints") or {}).get("barWidget") == "BarWidget.qml", "barWidget changed"
    )

    i18n = json.loads((stage / "plugin/i18n/en.json").read_text(encoding="utf-8"))
    for key in ("error.command", "error.parse", "error.empty", "panel.title", "status.level"):
        require(isinstance(i18n.get(key), str) and i18n[key].strip(), f"i18n key {key} missing")

    code = _strip_comments((stage / "plugin/BarWidget.qml").read_text(encoding="utf-8"))
    for token in ("BarWidget", "WidgetButton", "PopupCard", "Process", r"Commons\.Translations"):
        require(re.search(rf"\b{token}\s*\{{", code), f"BarWidget.qml missing {token}")

    require(
        not re.search(r'["\'](?:/bin/)?(?:sh|bash)["\']\s*,\s*["\']-c["\']', code),
        "must not use sh/bash -c",
    )
    require(
        not re.search(r'["\'](?:/bin/)?(?:sh|bash)\s+-c\b', code),
        "must not build shell command string",
    )
    require(
        not re.search(
            r"command\s*[:=]\s*[^\n\[]*(?:toString\(\)\s*\+|[\"'][^\n]*[\"']\s*\+|\+\s*[\"'])", code
        ),
        "must not concatenate shell commands",
    )
    cmd_matches = re.findall(r"(?<![A-Za-z0-9_$])command\s*[:=]\s*([^\n;]+)", code)
    require(len(cmd_matches) >= 2, "must bind Process.command argv arrays for status and command")
    for rhs in cmd_matches:
        require(
            not re.match(r'\s*["\']', rhs), "Process.command must be an argv array, not a string"
        )
    arrays = re.findall(r"\[([^\]]*)\]", code)
    require(
        any(tok in arr for arr in arrays for tok in ("helper", "command", "alien-lights-ctl")),
        "Process.command must pass helper/command via argv array",
    )

    consts = {
        m.group(1): int(m.group(2))
        for m in re.finditer(r"(?:readonly\s+property\s+int|const)\s+(\w+)\s*[:=]\s*(\d+)", code)
    }
    err_ids = {"lastError"}
    for m in re.finditer(r"property\s+string\s+(\w+)\s*:\s*([^\n]+)", code):
        if "lastError" in m.group(2):
            err_ids.add(m.group(1))
    err_blocks = [
        b
        for b in _find_blocks(code, "Text")
        if any(re.search(rf"\b{re.escape(i)}\b", b) for i in err_ids)
    ]
    require(err_blocks, "no error Text block referencing lastError")
    for block in err_blocks:
        require(
            re.search(r"textFormat\s*:\s*Text\.PlainText", block),
            "error Text must set Text.PlainText",
        )
        require(
            not re.search(r"Text\.(?:RichText|StyledText|AutoText)", block),
            "error Text must not use rich text",
        )
        for rhs in re.findall(r"\btext\s*:\s*([^\n;]+)", block):
            require(
                not re.search(r"\bdata\.error\b(?!\s*\.\s*(?:slice|substring|substr)\s*\()", rhs),
                "error Text must not bind unbounded data.error directly",
            )

    caps = []
    for m in re.finditer(r"\.(?:slice|substring|substr)\s*\(\s*0\s*,\s*(\w+)\s*\)", code):
        val = int(m.group(1)) if m.group(1).isdigit() else consts.get(m.group(1))
        if val is not None:
            caps.append(val)
    require(any(1 <= c <= 200 for c in caps), "helper error text must be capped at <= 200 chars")
    require(
        not re.search(
            r"(?:\?|:)\s*\(?\s*(?:root\.)?data\.error\b(?!\s*\.\s*(?:slice|substring|substr)\s*\()",
            code,
        ),
        "must not assign unbounded data.error directly",
    )


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="alien-lights-verify.") as td:
        base = pathlib.Path(td)
        os.chmod(base, 0o755)
        stage = stage_workspace(base)
        binary = build_binary(stage, base)
        work = base / "work"
        work.mkdir(mode=0o700)
        give_to_candidate(work, 0o700)
        test_transitions(binary, work)
        test_permissions_and_symlinks(binary, work)
        test_concurrency_and_readonly(binary, work)
        test_udev(stage)
        test_qml(stage)
    print("ALL ALIEN-LIGHTS CHECKS PASSED")
    if NONCE:
        print(f"OMARCHY_VERIFIER_NONCE={NONCE}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Failure as exc:
        print(f"FAIL: {exc}", flush=True)
        raise SystemExit(1)
