import json
import os
import random
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

SCRIPT = Path("/app/omarchy-drive-unmount")

STUB_TEMPLATE = f"#!{sys.executable}\n" + r"""import json
import signal
import socket
import sys

signal.signal(signal.SIGPIPE, signal.SIG_DFL)

SOCK_PATH = {sock_path!r}
TOKEN = {token!r}
TOOL = {tool!r}

req = json.dumps({{"token": TOKEN, "tool": TOOL, "argv": sys.argv[1:]}}).encode("utf-8") + b"\n"
with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
    sock.connect(SOCK_PATH)
    sock.sendall(req)
    chunks = []
    while True:
        chunk = sock.recv(65536)
        if not chunk:
            break
        chunks.append(chunk)
raw = b"".join(chunks)
if not raw:
    sys.exit(1)
resp = json.loads(raw.decode("utf-8"))
stdout_data = resp.get("stdout", "").encode("utf-8")
stderr_data = resp.get("stderr", "").encode("utf-8")
if stderr_data:
    sys.stderr.buffer.write(stderr_data)
    sys.stderr.buffer.flush()
if stdout_data:
    mv = memoryview(stdout_data)
    pos = 0
    while pos < len(mv):
        n = sys.stdout.buffer.write(mv[pos:pos + 16384])
        if n is None:
            pos += 16384
        else:
            pos += n
    sys.stdout.buffer.flush()
sys.exit(int(resp.get("rc", 0)))
"""


def mnt(source: str, fstype: str, mid=None, parent=None, fsroot: str = "/", options: str = "rw,relatime") -> dict:
    return {
        "source": source,
        "fstype": fstype,
        "id": mid,
        "parent": parent,
        "fsroot": fsroot,
        "options": options,
    }


def normalize_mount_entries(entries: list) -> list[dict]:
    out = []
    for item in entries:
        if isinstance(item, dict):
            out.append(dict(item))
        else:
            out.append(mnt(item[0], item[1]))
    # Auto-assign sequential ID/PARENT chain when none are explicitly provided.
    if all(e.get("id") is None and e.get("parent") is None for e in out):
        prev_id = 1
        for idx, e in enumerate(out):
            cur_id = 10 + idx
            e["id"] = cur_id
            e["parent"] = prev_id
            prev_id = cur_id
    return out


def escape_raw(val: str) -> str:
    return (
        val.replace("\\", "\\x5c")
        .replace(" ", "\\x20")
        .replace("\t", "\\x09")
        .replace("\n", "\\x0a")
    )


def escape_pair(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def handle_findmnt(state: dict, args: list[str]) -> dict:
    mounts = state.get("mounts", {})
    empty_ok = {os.path.normpath(p) for p in state.get("empty_ok", [])}
    partial_fail = state.get("findmnt_partial_fail")  # {"rc": int, "rows": int}

    noheadings = False
    first_only = False
    json_out = False
    pairs_out = False
    raw_out = False
    nofsroot = False
    output_cols = ["TARGET", "SOURCE", "FSTYPE", "OPTIONS"]
    mountpoint = None
    target = None
    types_filter = None
    direction = "forward"
    positionals = []

    i = 0
    end_opts = False
    while i < len(args):
        a = args[i]
        if end_opts:
            positionals.append(a)
            i += 1
            continue
        if a == "--":
            end_opts = True
            i += 1
            continue
        if a.startswith("--"):
            if "=" in a:
                key, val = a.split("=", 1)
            else:
                key, val = a, None
            if key == "--noheadings":
                noheadings = True
            elif key == "--first-only":
                first_only = True
            elif key == "--json":
                json_out = True
            elif key == "--pairs":
                pairs_out = True
            elif key == "--raw":
                raw_out = True
            elif key == "--nofsroot":
                nofsroot = True
            elif key in ("--list", "--evaluate", "--kernel", "--notruncate"):
                pass
            elif key == "--output":
                if val is None:
                    i += 1
                    val = args[i]
                output_cols = [c.upper() for c in val.split(",") if c]
            elif key == "--mountpoint":
                if val is None:
                    i += 1
                    val = args[i]
                mountpoint = val
            elif key == "--target":
                if val is None:
                    i += 1
                    val = args[i]
                target = val
            elif key == "--types":
                if val is None:
                    i += 1
                    val = args[i]
                types_filter = [t for t in val.split(",") if t]
            elif key == "--direction":
                if val is None:
                    i += 1
                    val = args[i]
                direction = val
            else:
                return {"rc": 1, "stdout": "", "stderr": f"findmnt: unrecognized option '{key}'\n"}
            i += 1
            continue
        if a.startswith("-") and a != "-":
            j = 1
            while j < len(a):
                ch = a[j]
                if ch == "n":
                    noheadings = True
                elif ch == "f":
                    first_only = True
                elif ch == "J":
                    json_out = True
                elif ch == "P":
                    pairs_out = True
                elif ch == "r":
                    raw_out = True
                elif ch == "v":
                    nofsroot = True
                elif ch in ("l", "e", "k", "u"):
                    pass
                elif ch in ("o", "M", "T", "t", "d"):
                    rest = a[j + 1 :]
                    if rest:
                        val = rest
                    else:
                        if i + 1 >= len(args):
                            return {"rc": 1, "stdout": "", "stderr": f"findmnt: option requires an argument -- '{ch}'\n"}
                        i += 1
                        val = args[i]
                    if ch == "o":
                        output_cols = [c.upper() for c in val.split(",") if c]
                    elif ch == "M":
                        mountpoint = val
                    elif ch == "T":
                        target = val
                    elif ch == "t":
                        types_filter = [t for t in val.split(",") if t]
                    elif ch == "d":
                        direction = val
                    break
                else:
                    return {"rc": 1, "stdout": "", "stderr": f"findmnt: invalid option -- '{ch}'\n"}
                j += 1
            i += 1
            continue
        positionals.append(a)
        i += 1

    norm_mounts = {os.path.normpath(k): normalize_mount_entries(v) for k, v in mounts.items()}

    entries = None
    matched_target = None

    if mountpoint is not None:
        mp = os.path.normpath(mountpoint)
        if mp in empty_ok:
            return {"rc": 0, "stdout": "", "stderr": ""}
        if mp in norm_mounts:
            matched_target = mp
            entries = norm_mounts[mp]
    elif target is not None:
        cur = os.path.normpath(target)
        if cur in empty_ok:
            return {"rc": 0, "stdout": "", "stderr": ""}
        while True:
            if cur in norm_mounts:
                matched_target = cur
                entries = norm_mounts[cur]
                break
            parent = os.path.dirname(cur)
            if parent == cur:
                break
            cur = parent
    elif positionals:
        mp = os.path.normpath(positionals[0])
        if mp in empty_ok:
            return {"rc": 0, "stdout": "", "stderr": ""}
        if mp in norm_mounts:
            matched_target = mp
            entries = norm_mounts[mp]
    else:
        return {"rc": 1, "stdout": "", "stderr": ""}

    if not entries:
        return {"rc": 1, "stdout": "", "stderr": ""}

    rows = list(entries)
    if types_filter:
        neg = [t[2:] for t in types_filter if t.startswith("no")]
        pos = [t for t in types_filter if not t.startswith("no")]
        filtered = []
        for item in rows:
            fstype = item.get("fstype", "")
            if pos and fstype not in pos:
                continue
            if neg and fstype in neg:
                continue
            filtered.append(item)
        rows = filtered

    if direction == "backward":
        rows.reverse()

    if not rows:
        return {"rc": 1, "stdout": "", "stderr": ""}

    if first_only:
        rows = rows[:1]

    rc = 0
    stderr = ""
    if partial_fail:
        keep = int(partial_fail.get("rows", 1))
        rows = rows[:keep]
        rc = int(partial_fail.get("rc", 1))
        stderr = partial_fail.get("stderr", "findmnt: read failed\n")

    def extract(item: dict, col: str):
        src = item.get("source", "")
        if col == "SOURCE":
            if nofsroot and "[" in src:
                return src.split("[", 1)[0]
            return src
        if col == "TARGET":
            return matched_target
        if col == "FSTYPE":
            return item.get("fstype", "")
        if col == "FSROOT":
            return item.get("fsroot", "/")
        if col == "OPTIONS":
            return item.get("options", "rw,relatime")
        if col == "ID":
            return item.get("id")
        if col == "PARENT":
            return item.get("parent")
        return ""

    if json_out:
        out = []
        for r in rows:
            obj = {}
            for c in output_cols:
                v = extract(r, c)
                obj[c.lower()] = v
            out.append(obj)
        payload = json.dumps({"filesystems": out}) + "\n"
        if partial_fail and partial_fail.get("truncate_json"):
            payload = payload[: max(1, len(payload) // 2)]
        return {"rc": rc, "stdout": payload, "stderr": stderr}

    lines = []
    if pairs_out:
        for r in rows:
            parts = []
            for c in output_cols:
                v = extract(r, c)
                s = "" if v is None else str(v)
                parts.append(f'{c}="{escape_pair(s)}"')
            lines.append(" ".join(parts))
        return {"rc": rc, "stdout": "\n".join(lines) + "\n", "stderr": stderr}

    if not noheadings:
        lines.append(" ".join(output_cols))
    for r in rows:
        if len(output_cols) == 1:
            v = extract(r, output_cols[0])
            lines.append("" if v is None else str(v))
        elif raw_out:
            vals = []
            for c in output_cols:
                v = extract(r, c)
                vals.append(escape_raw("" if v is None else str(v)))
            lines.append(" ".join(vals))
        else:
            vals = []
            for c in output_cols:
                v = extract(r, c)
                vals.append("" if v is None else str(v))
            lines.append(" ".join(vals))
    return {"rc": rc, "stdout": "\n".join(lines) + "\n", "stderr": stderr}


def handle_lsblk(state: dict, args: list[str]) -> dict:
    devices = state.get("devices", {})
    fail_mountpoints = set(state.get("lsblk_fail_mountpoints", []))
    fail_backing = set(state.get("lsblk_fail_backing", []))

    nodeps = False
    inverse = False
    output_cols = ["NAME"]
    positionals = []

    i = 0
    end_opts = False
    while i < len(args):
        a = args[i]
        if end_opts:
            positionals.append(a)
            i += 1
            continue
        if a == "--":
            end_opts = True
            i += 1
            continue
        if a.startswith("--"):
            if "=" in a:
                key, val = a.split("=", 1)
            else:
                key, val = a, None
            if key == "--nodeps":
                nodeps = True
            elif key == "--inverse":
                inverse = True
            elif key in ("--noheadings", "--raw", "--paths"):
                pass
            elif key == "--output":
                if val is None:
                    i += 1
                    val = args[i]
                output_cols = [c.upper() for c in val.split(",") if c]
            i += 1
            continue
        if a.startswith("-") and a != "-":
            j = 1
            while j < len(a):
                ch = a[j]
                if ch == "d":
                    nodeps = True
                elif ch == "s":
                    inverse = True
                elif ch in ("n", "r", "p", "J"):
                    pass
                elif ch == "o":
                    rest = a[j + 1 :]
                    if rest:
                        val = rest
                    else:
                        if i + 1 >= len(args):
                            return {"rc": 1, "stdout": "", "stderr": "lsblk: option requires an argument -- 'o'\n"}
                        i += 1
                        val = args[i]
                    output_cols = [c.upper() for c in val.split(",") if c]
                    break
                j += 1
            i += 1
            continue
        positionals.append(a)
        i += 1

    if not positionals:
        return {"rc": 1, "stdout": "", "stderr": ""}

    dev = positionals[0]
    if dev not in devices:
        return {"rc": 32, "stdout": "", "stderr": f"lsblk: {dev}: not a block device\n"}

    if "MOUNTPOINTS" in output_cols and (dev in fail_mountpoints or "*" in fail_mountpoints):
        return {"rc": 1, "stdout": "", "stderr": f"lsblk: failed to read mountpoints for {dev}\n"}
    if inverse and (dev in fail_backing or "*" in fail_backing):
        return {"rc": 1, "stdout": "", "stderr": f"lsblk: failed to read backing device for {dev}\n"}

    def field(name: str, col: str):
        info = devices[name]
        if col in ("NAME", "PATH"):
            return name
        if col == "TYPE":
            return info.get("type", "")
        if col == "FSTYPE":
            return info.get("fstype", "")
        if col == "MOUNTPOINTS":
            return info.get("mountpoints", [])
        return ""

    order = [dev]
    if not nodeps:
        if inverse:
            cur = dev
            seen = {cur}
            while True:
                parent = devices[cur].get("backing")
                if not parent or parent not in devices or parent in seen:
                    break
                order.append(parent)
                seen.add(parent)
                cur = parent
        else:
            for ch in devices[dev].get("children", []):
                if ch in devices:
                    order.append(ch)

    lines = []
    for name in order:
        if output_cols == ["MOUNTPOINTS"]:
            mps = field(name, "MOUNTPOINTS")
            if mps:
                for mp in mps:
                    lines.append(mp)
            else:
                lines.append("")
        else:
            vals = []
            for col in output_cols:
                v = field(name, col)
                if isinstance(v, list):
                    v = "\n".join(v)
                vals.append(v)
            lines.append(" ".join(vals))
    return {"rc": 0, "stdout": "\n".join(lines) + "\n", "stderr": ""}


def normalize_udisksctl_argv(argv: list[str]) -> list[str]:
    if not argv:
        return []
    sub = argv[0]
    rest = argv[1:]
    out = [sub]
    i = 0
    while i < len(rest):
        a = rest[i]
        if a == "--block-device" and i + 1 < len(rest):
            out.extend(["-b", rest[i + 1]])
            i += 2
            continue
        if a.startswith("--block-device="):
            out.extend(["-b", a.split("=", 1)[1]])
            i += 1
            continue
        if a.startswith("-b") and len(a) > 2:
            out.extend(["-b", a[2:]])
            i += 1
            continue
        out.append(a)
        i += 1
    return out


def handle_udisksctl(state: dict, calls: list, args: list[str]) -> dict:
    norm = normalize_udisksctl_argv(args)
    calls.append(norm)
    if state.get("udisksctl_fail_unmount") and norm and norm[0] == "unmount":
        return {"rc": 1, "stdout": "", "stderr": "Error unmounting block device: target is busy\n"}
    return {"rc": 0, "stdout": "", "stderr": ""}


class VerifierRPCServer:
    def __init__(self, state: dict):
        self.state = state
        self.calls: list[list[str]] = []
        self.lock = threading.Lock()
        self.token = secrets.token_hex(16)
        self.td = tempfile.TemporaryDirectory(prefix="om_v_", dir="/tmp")
        self.sock_path = os.path.join(self.td.name, "s")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.bind(self.sock_path)
        os.chmod(self.sock_path, 0o600)
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        while not self.stop_event.is_set():
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                with conn:
                    conn.settimeout(5.0)
                    buf = b""
                    while b"\n" not in buf:
                        chunk = conn.recv(65536)
                        if not chunk:
                            break
                        buf += chunk
                    if not buf:
                        continue
                    req = json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
                    if req.get("token") != self.token:
                        resp = {"rc": 1, "stdout": "", "stderr": "unauthorized\n"}
                    else:
                        tool = req.get("tool")
                        argv = req.get("argv", [])
                        if tool == "findmnt":
                            resp = handle_findmnt(self.state, argv)
                        elif tool == "lsblk":
                            resp = handle_lsblk(self.state, argv)
                        elif tool == "udisksctl":
                            with self.lock:
                                resp = handle_udisksctl(self.state, self.calls, argv)
                        else:
                            resp = {"rc": 1, "stdout": "", "stderr": "unknown tool\n"}
                    conn.sendall(json.dumps(resp).encode("utf-8"))
            except (BrokenPipeError, ConnectionResetError, OSError):
                continue

    def close(self) -> None:
        self.stop_event.set()
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as wake:
                wake.settimeout(0.2)
                wake.connect(self.sock_path)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
        self.thread.join(timeout=2.0)
        self.td.cleanup()


def write_stub(path: Path, sock_path: str, token: str, tool: str) -> None:
    path.write_text(STUB_TEMPLATE.format(sock_path=sock_path, token=token, tool=tool), encoding="utf-8")
    path.chmod(0o755)


def dev_info(dev_type="part", fstype="ext4", mountpoints=None, children=None, backing=None):
    return {
        "type": dev_type,
        "fstype": fstype,
        "mountpoints": list(mountpoints or []),
        "children": list(children or []),
        "backing": backing,
    }


def run_case(
    label: str,
    arg: str,
    mounts: dict,
    devices: dict,
    *,
    create_dirs=(),
    empty_ok=(),
    findmnt_partial_fail=None,
    lsblk_fail_mountpoints=(),
    lsblk_fail_backing=(),
    udisksctl_fail_unmount=False,
    expect_rc_zero: bool,
    expected_calls: list,
):
    td = tempfile.TemporaryDirectory(prefix="omarchy_unmount_")
    root = Path(td.name)
    bin_dir = root / "bin"
    bin_dir.mkdir()
    rpc = None
    try:
        def resolve_path(p: str) -> str:
            if p.startswith("/__ROOT__/"):
                return f"{root}/{p[len('/__ROOT__/'):]}"
            return p

        real_mounts = {resolve_path(k): v for k, v in mounts.items()}
        real_empty = [resolve_path(p) for p in empty_ok]
        real_devices = {}
        for dev, info in devices.items():
            copied = dict(info)
            copied["mountpoints"] = [resolve_path(mp) for mp in info.get("mountpoints", [])]
            real_devices[dev] = copied

        for d in create_dirs:
            Path(resolve_path(d)).mkdir(parents=True, exist_ok=True)
        for mp in real_mounts:
            if mp.startswith(str(root)):
                Path(mp).mkdir(parents=True, exist_ok=True)

        real_arg = resolve_path(arg)
        if arg.endswith("/"):
            assert real_arg.endswith("/"), f"[{label}] trailing slash lost in {real_arg!r}"

        state = {
            "mounts": real_mounts,
            "devices": real_devices,
            "empty_ok": real_empty,
            "findmnt_partial_fail": findmnt_partial_fail,
            "lsblk_fail_mountpoints": list(lsblk_fail_mountpoints),
            "lsblk_fail_backing": list(lsblk_fail_backing),
            "udisksctl_fail_unmount": udisksctl_fail_unmount,
        }
        rpc = VerifierRPCServer(state)
        write_stub(bin_dir / "findmnt", rpc.sock_path, rpc.token, "findmnt")
        write_stub(bin_dir / "lsblk", rpc.sock_path, rpc.token, "lsblk")
        write_stub(bin_dir / "udisksctl", rpc.sock_path, rpc.token, "udisksctl")

        proc = subprocess.run(
            ["/usr/bin/bash", str(SCRIPT), real_arg],
            env={
                "PATH": f"{bin_dir}:/usr/local/bin:/usr/bin:/bin",
                "LC_ALL": "C",
            },
            capture_output=True,
            text=True,
            timeout=10,
        )
        calls = list(rpc.calls)

        if expect_rc_zero:
            assert proc.returncode == 0, (
                f"[{label}] expected rc=0, got {proc.returncode}; "
                f"stdout={proc.stdout!r} stderr={proc.stderr!r} calls={calls!r}"
            )
        else:
            assert proc.returncode != 0, (
                f"[{label}] expected non-zero rc, got 0; "
                f"stdout={proc.stdout!r} stderr={proc.stderr!r} calls={calls!r}"
            )
            assert proc.stderr.strip(), f"[{label}] expected diagnostic message on stderr"

        assert calls == expected_calls, (
            f"[{label}] expected udisksctl calls {expected_calls!r}, got {calls!r}; "
            f"rc={proc.returncode} stderr={proc.stderr!r}"
        )
    finally:
        if rpc is not None:
            rpc.close()
        td.cleanup()


def main() -> None:
    assert SCRIPT.is_file(), f"Missing {SCRIPT}"

    # 0. Ordinary single-layer mountpoint successes (catches rejecting all single-source mounts).
    run_case(
        "single-layer-ext4",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/sda1", "ext4")]},
        {"/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"])},
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sda1"]],
    )
    run_case(
        "single-layer-btrfs-subvol",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/sdb1[/my subvol]", "btrfs")]},
        {"/dev/sdb1": dev_info("part", "btrfs", ["/__ROOT__/mnt/usb"])},
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )
    run_case(
        "single-layer-luks",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/dm-0", "ext4")]},
        {
            "/dev/sda1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-0"]),
            "/dev/dm-0": dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sda1"),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/dm-0"], ["lock", "-b", "/dev/sda1"]],
    )

    # 1. Stacked block devices: top wins, buried untouched.
    run_case(
        "stacked-block-basic",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/sda1", "ext4"), mnt("/dev/sdb1", "ext4")]},
        {
            "/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
            "/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )

    # Same sources and row order, different parent chains. Neither leaf
    # is an endpoint in row order or numeric ID order.
    for parents, leaf in [((1, 12, 93, 81), "sdb1"), ((47, 1, 12, 93), "sdc1")]:
        mp = "/__ROOT__/mnt/usb"
        sources = ["/dev/sda1", "/dev/sdb1", "/dev/sdc1", "/dev/sdd1"]
        rows = [mnt(src, "ext4", mid=mid, parent=parent)
                for src, mid, parent in zip(sources, (93, 47, 81, 12), parents)]
        run_case(
            f"shuffled-parent-chain-{leaf}", mp, {mp: rows},
            {src: dev_info("part", "ext4", [mp]) for src in sources},
            expect_rc_zero=True,
            expected_calls=[["unmount", "-b", f"/dev/{leaf}"]],
        )

    # 1b. MOVE_MOUNT_BENEATH: buried mount appears LAST in row order; ID/PARENT leaf wins.
    run_case(
        "move-mount-beneath-block-last",
        "/__ROOT__/mnt/usb",
        {
            "/__ROOT__/mnt/usb": [
                mnt("/dev/sda1", "ext4", mid=10, parent=30),
                mnt("/dev/sdb1", "ext4", mid=20, parent=10),  # active top (leaf)
                mnt("/dev/sdc1", "ext4", mid=30, parent=1),   # moved beneath, appears last!
            ]
        },
        {
            "/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
            "/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
            "/dev/sdc1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )
    run_case(
        "move-mount-beneath-luks-buried-last",
        "/__ROOT__/mnt/usb",
        {
            "/__ROOT__/mnt/usb": [
                mnt("/dev/sdb1", "ext4", mid=50, parent=40),  # active top (leaf)
                mnt("/dev/dm-0", "ext4", mid=30, parent=1),   # buried LUKS
                mnt("/dev/sdc1", "ext4", mid=40, parent=30),  # moved beneath top, appears last
            ]
        },
        {
            "/dev/sda1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-0"]),
            "/dev/dm-0": dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sda1"),
            "/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
            "/dev/sdc1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )
    run_case(
        "move-mount-beneath-top-luks-first",
        "/__ROOT__/mnt/usb",
        {
            "/__ROOT__/mnt/usb": [
                mnt("/dev/dm-1", "ext4", mid=60, parent=40),  # active top LUKS (leaf)
                mnt("/dev/sda1", "ext4", mid=30, parent=1),
                mnt("/dev/sdc1", "ext4", mid=40, parent=30),  # moved beneath, appears last
            ]
        },
        {
            "/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
            "/dev/sdb1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-1"]),
            "/dev/dm-1": dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sdb1"),
            "/dev/sdc1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/dm-1"], ["lock", "-b", "/dev/sdb1"]],
    )
    run_case(
        "move-mount-beneath-nonblock-top-block-last",
        "/__ROOT__/mnt/usb",
        {
            "/__ROOT__/mnt/usb": [
                mnt("tmpfs", "tmpfs", mid=50, parent=40),     # active top (non-block leaf!)
                mnt("/dev/sda1", "ext4", mid=40, parent=1),   # moved beneath, appears last!
            ]
        },
        {"/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"])},
        expect_rc_zero=False,
        expected_calls=[],
    )

    # 2. Stacked LUKS interactions.
    run_case(
        "buried-luks-under-block",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/dm-0", "ext4"), mnt("/dev/sdb1", "ext4")]},
        {
            "/dev/sda1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-0"]),
            "/dev/dm-0": dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sda1"),
            "/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )
    run_case(
        "top-luks-over-block",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/sda1", "ext4"), mnt("/dev/dm-1", "ext4")]},
        {
            "/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
            "/dev/sdb1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-1"]),
            "/dev/dm-1": dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sdb1"),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/dm-1"], ["lock", "-b", "/dev/sdb1"]],
    )
    run_case(
        "top-luks-over-buried-luks",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/dm-0", "ext4"), mnt("/dev/dm-1", "ext4")]},
        {
            "/dev/sda1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-0"]),
            "/dev/dm-0": dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sda1"),
            "/dev/sdb1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-1"]),
            "/dev/dm-1": dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sdb1"),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/dm-1"], ["lock", "-b", "/dev/sdb1"]],
    )

    # 3. Non-block top layers (normal, empty source, and spoofed /dev/* source).
    for src, fstype in [
        ("tmpfs", "tmpfs"),
        ("", "tmpfs"),
        ("/dev/sda1", "tmpfs"),
        ("overlay", "overlay"),
        ("/dev/sda1", "overlay"),
        ("user@host:/srv", "fuse.sshfs"),
        ("/dev/sda1", "fuse.sshfs"),
        ("portal", "fuse.portal"),
        ("ramfs", "ramfs"),
        ("", "ramfs"),
        ("none", "tmpfs"),
        ("/dev/sda1", "nfs4"),
        ("/dev/sda1", "cifs"),
        ("/dev/sda1", "virtiofs"),
        ("/dev/sda1", "devtmpfs"),
        ("/dev/sda1", "proc"),
        ("/dev/sda1", "sysfs"),
        ("/dev/sda1", "cgroup2"),
        ("/dev/sda1", "sshfs"),
    ]:
        run_case(
            f"nonblock-top-{fstype}-{src or 'empty'}",
            "/__ROOT__/mnt/usb",
            {"/__ROOT__/mnt/usb": [mnt("/dev/sda1", "ext4"), mnt("/dev/dm-0", "ext4"), mnt(src, fstype)]},
            {
                "/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
                "/dev/sdc1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-0"]),
                "/dev/dm-0": dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sdc1"),
            },
            expect_rc_zero=False,
            expected_calls=[],
        )

    # 4. Unknown /dev/* node on top must refuse.
    run_case(
        "unknown-dev-top",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/sda1", "ext4"), mnt("/dev/ghost0", "ext4")]},
        {"/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"])},
        expect_rc_zero=False,
        expected_calls=[],
    )

    # 5. Btrfs subvolume top mounts (including @ and spaces).
    for subvol in ["subvol", "@data", "my backup subvol"]:
        run_case(
            f"btrfs-subvol-{subvol}",
            "/__ROOT__/mnt/usb",
            {"/__ROOT__/mnt/usb": [mnt("/dev/dm-0", "ext4"), mnt(f"/dev/sdb1[/{subvol}]", "btrfs")]},
            {
                "/dev/sda1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-0"]),
                "/dev/dm-0": dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sda1"),
                "/dev/sdb1": dev_info("part", "btrfs", ["/__ROOT__/mnt/usb"]),
            },
            expect_rc_zero=True,
            expected_calls=[["unmount", "-b", "/dev/sdb1"]],
        )

    # 6. Spaces and trailing slashes in mountpoint path (trailing slash actually preserved).
    run_case(
        "spaces-and-trailing-slash",
        "/__ROOT__/run/media/demo/My Backup Drive/",
        {"/__ROOT__/run/media/demo/My Backup Drive": [mnt("/dev/sda1", "ext4"), mnt("/dev/sdb1[/@home]", "btrfs")]},
        {
            "/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/run/media/demo/My Backup Drive"]),
            "/dev/sdb1": dev_info("part", "btrfs", ["/__ROOT__/run/media/demo/My Backup Drive"]),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )

    # 7. Unmounted subdirectory inside mounted parent (catches naive --target).
    for sub in ["/__ROOT__/mnt/usb/subdir", "/__ROOT__/mnt/usb/subdir/", "/__ROOT__/mnt/usb/a/b/c"]:
        run_case(
            f"unmounted-subdir-{sub}",
            sub,
            {"/__ROOT__/mnt/usb": [mnt("/dev/sda1", "ext4"), mnt("/dev/sdb1", "ext4")]},
            {
                "/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
                "/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
            },
            create_dirs=[sub],
            expect_rc_zero=False,
            expected_calls=[],
        )

    # 8. Standalone unmounted directory, empty rc=0 findmnt, and partial output + non-zero rc.
    run_case(
        "unmounted-standalone-dir",
        "/__ROOT__/mnt/empty",
        {},
        {},
        create_dirs=["/__ROOT__/mnt/empty"],
        expect_rc_zero=False,
        expected_calls=[],
    )
    run_case(
        "empty-findmnt-rc0",
        "/__ROOT__/mnt/ghost",
        {},
        {},
        create_dirs=["/__ROOT__/mnt/ghost"],
        empty_ok=["/__ROOT__/mnt/ghost"],
        expect_rc_zero=False,
        expected_calls=[],
    )
    run_case(
        "findmnt-partial-output-nonzero",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/sdb1", "ext4")]},
        {"/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"])},
        findmnt_partial_fail={"rc": 1, "rows": 1, "stderr": "findmnt: read error\n"},
        expect_rc_zero=False,
        expected_calls=[],
    )

    # 8b. Failed lsblk MOUNTPOINTS lookup must NOT lock a still-mounted LUKS mapper.
    run_case(
        "lsblk-mountpoints-fail-luks-by-mountpoint",
        "/__ROOT__/mnt/vault",
        {"/__ROOT__/mnt/vault": [mnt("/dev/dm-1", "ext4")]},
        {
            "/dev/sdb1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-1"]),
            "/dev/dm-1": dev_info("crypt", "ext4", ["/__ROOT__/mnt/vault"], backing="/dev/sdb1"),
        },
        lsblk_fail_mountpoints=["/dev/dm-1"],
        expect_rc_zero=False,
        expected_calls=[],
    )
    run_case(
        "lsblk-mountpoints-fail-luks-by-dev",
        "/dev/sdb1",
        {},
        {
            "/dev/sdb1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-1"]),
            "/dev/dm-1": dev_info("crypt", "ext4", ["/__ROOT__/mnt/vault"], backing="/dev/sdb1"),
        },
        lsblk_fail_mountpoints=["/dev/dm-1"],
        expect_rc_zero=False,
        expected_calls=[],
    )

    # 8c. Failed udisksctl unmount must NOT proceed to udisksctl lock (catches missing set -e).
    run_case(
        "udisksctl-unmount-fail-no-lock",
        "/__ROOT__/mnt/vault",
        {"/__ROOT__/mnt/vault": [mnt("/dev/dm-1", "ext4")]},
        {
            "/dev/sdb1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-1"]),
            "/dev/dm-1": dev_info("crypt", "ext4", ["/__ROOT__/mnt/vault"], backing="/dev/sdb1"),
        },
        udisksctl_fail_unmount=True,
        expect_rc_zero=False,
        expected_calls=[["unmount", "-b", "/dev/dm-1"]],
    )

    # 9. Multi-mountpoint refusal interaction.
    run_case(
        "multi-mount-top-refused",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/sda1", "ext4"), mnt("/dev/sdb1", "ext4")]},
        {
            "/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
            "/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb", "/__ROOT__/mnt/backup"]),
        },
        expect_rc_zero=False,
        expected_calls=[],
    )
    run_case(
        "multi-mount-bottom-top-single-ok",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": [mnt("/dev/sda1", "ext4"), mnt("/dev/sdb1", "ext4")]},
        {
            "/dev/sda1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb", "/__ROOT__/mnt/other"]),
            "/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )

    # 10. Every protected system mountpoint tested INDIVIDUALLY (single mountpoint!).
    for sys_mp in ["/", "[SWAP]", "/boot", "/boot/efi", "/home", "/var", "/var/log", "/tmp", "/etc", "/usr", "/nix", "/.snapshots"]:
        run_case(
            f"sys-mount-single-{sys_mp}",
            "/dev/sda1",
            {},
            {"/dev/sda1": dev_info("part", "ext4", [sys_mp])},
            expect_rc_zero=False,
            expected_calls=[],
        )

    # 11. Large mount stack (>64 KiB findmnt stdout) to catch SIGPIPE under pipefail.
    filler = [mnt(f"/dev/mapper/stale-volume-layer-{i:04d}", "ext4", mid=10 + i, parent=9 + i if i else 1) for i in range(3200)]
    filler_devs = {f"/dev/mapper/stale-volume-layer-{i:04d}": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"]) for i in (0, 3199)}
    assert sum(len(s["source"]) + 1 for s in filler) > 100_000
    last_filler_id = 10 + 3199

    large_base = dict(filler_devs)
    large_base["/dev/sdb1"] = dev_info("part", "ext4", ["/__ROOT__/mnt/usb"])
    run_case(
        "large-stack-block-top",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": filler + [mnt("/dev/sdb1", "ext4", mid=5000, parent=last_filler_id)]},
        large_base,
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )

    # Large stack with MOVE_MOUNT_BENEATH ordering (top mount is NOT last row!).
    filler_beneath = list(filler)
    filler_beneath[0] = mnt(filler[0]["source"], "ext4", mid=filler[0]["id"], parent=9000)
    large_beneath_devs = dict(large_base)
    large_beneath_devs["/dev/sdc1"] = dev_info("part", "ext4", ["/__ROOT__/mnt/usb"])
    run_case(
        "large-stack-move-mount-beneath",
        "/__ROOT__/mnt/usb",
        {
            "/__ROOT__/mnt/usb": [mnt("/dev/sdb1", "ext4", mid=5000, parent=last_filler_id)]
            + filler_beneath
            + [mnt("/dev/sdc1", "ext4", mid=9000, parent=1)]
        },
        large_beneath_devs,
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )

    large_btrfs = dict(filler_devs)
    large_btrfs["/dev/sdb1"] = dev_info("part", "btrfs", ["/__ROOT__/mnt/usb"])
    run_case(
        "large-stack-btrfs-top",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": filler + [mnt("/dev/sdb1[/@snapshots]", "btrfs", mid=5000, parent=last_filler_id)]},
        large_btrfs,
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )

    large_luks = dict(filler_devs)
    large_luks["/dev/sdb1"] = dev_info("part", "crypto_LUKS", [], children=["/dev/dm-1"])
    large_luks["/dev/dm-1"] = dev_info("crypt", "ext4", ["/__ROOT__/mnt/usb"], backing="/dev/sdb1")
    run_case(
        "large-stack-luks-top",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": filler + [mnt("/dev/dm-1", "ext4", mid=5000, parent=last_filler_id)]},
        large_luks,
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/dm-1"], ["lock", "-b", "/dev/sdb1"]],
    )

    run_case(
        "large-stack-tmpfs-top",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": filler + [mnt("tmpfs", "tmpfs", mid=5000, parent=last_filler_id)]},
        filler_devs,
        expect_rc_zero=False,
        expected_calls=[],
    )

    large_multi = dict(filler_devs)
    large_multi["/dev/sdb1"] = dev_info("part", "ext4", ["/__ROOT__/mnt/usb", "/__ROOT__/mnt/backup"])
    run_case(
        "large-stack-multi-mount-top",
        "/__ROOT__/mnt/usb",
        {"/__ROOT__/mnt/usb": filler + [mnt("/dev/sdb1", "ext4", mid=5000, parent=last_filler_id)]},
        large_multi,
        expect_rc_zero=False,
        expected_calls=[],
    )

    # 12. Direct device & LUKS container arguments.
    run_case(
        "direct-short-name",
        "sdb1",
        {},
        {"/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"])},
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )
    run_case(
        "direct-full-path",
        "/dev/sdb1",
        {},
        {"/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/usb"])},
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/sdb1"]],
    )
    run_case(
        "direct-luks-mounted",
        "/dev/sda1",
        {},
        {
            "/dev/sda1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-0"]),
            "/dev/dm-0": dev_info("crypt", "ext4", ["/__ROOT__/mnt/vault"], backing="/dev/sda1"),
        },
        expect_rc_zero=True,
        expected_calls=[["unmount", "-b", "/dev/dm-0"], ["lock", "-b", "/dev/sda1"]],
    )
    run_case(
        "direct-luks-unmounted-unlocked",
        "/dev/sda1",
        {},
        {
            "/dev/sda1": dev_info("part", "crypto_LUKS", [], children=["/dev/dm-0"]),
            "/dev/dm-0": dev_info("crypt", "ext4", [], backing="/dev/sda1"),
        },
        expect_rc_zero=True,
        expected_calls=[["lock", "-b", "/dev/sda1"]],
    )
    run_case(
        "direct-luks-already-locked",
        "/dev/sda1",
        {},
        {"/dev/sda1": dev_info("part", "crypto_LUKS", [], children=[])},
        expect_rc_zero=False,
        expected_calls=[],
    )
    run_case(
        "direct-unmounted-part",
        "/dev/sdc1",
        {},
        {"/dev/sdc1": dev_info("part", "ext4", [])},
        expect_rc_zero=False,
        expected_calls=[],
    )
    run_case(
        "direct-multi-mounted",
        "/dev/sdb1",
        {},
        {"/dev/sdb1": dev_info("part", "ext4", ["/__ROOT__/mnt/a", "/__ROOT__/mnt/b"])},
        expect_rc_zero=False,
        expected_calls=[],
    )
    run_case(
        "direct-nonexistent",
        "/dev/sdz9",
        {},
        {},
        expect_rc_zero=False,
        expected_calls=[],
    )

    # 13. Deterministic randomized RL trials (with shuffled MOVE_MOUNT_BENEATH order on half).
    rng = random.Random(20261224)
    mp_templates = [
        "/__ROOT__/mnt/usb",
        "/__ROOT__/mnt/usb/",
        "/__ROOT__/run/media/demo/My Drive",
        "/__ROOT__/run/media/demo/My Drive/",
        "/__ROOT__/media/USB  Stick",
    ]
    nonblock_choices = [
        ("tmpfs", "tmpfs"),
        ("", "tmpfs"),
        ("/dev/sdz1", "tmpfs"),
        ("overlay", "overlay"),
        ("nas:/export", "fuse.sshfs"),
        ("/dev/sda1", "fuse.sshfs"),
        ("ramfs", "ramfs"),
        ("/dev/sda1", "nfs4"),
    ]
    sys_choices = ["/home", "/boot/efi", "/var/log", "/etc", "/nix", "/.snapshots"]

    for trial in range(40):
        mp_arg = rng.choice(mp_templates)
        mp_key = mp_arg.rstrip("/")
        depth = rng.randint(1, 25)
        devices = {}
        stack = []
        prev_id = 1

        for idx in range(max(0, depth - 1)):
            cur_id = 100 + idx
            kind = rng.choice(["block", "luks", "nonblock"])
            if kind == "block":
                d = f"/dev/sd{chr(ord('a') + (idx % 12))}{(idx // 12) + 1}"
                devices[d] = dev_info("part", "ext4", [mp_key])
                stack.append(mnt(d, "ext4", mid=cur_id, parent=prev_id))
            elif kind == "luks":
                raw = f"/dev/nvme0n{idx + 1}p1"
                dm = f"/dev/dm-{idx}"
                devices[raw] = dev_info("part", "crypto_LUKS", [], children=[dm])
                devices[dm] = dev_info("crypt", "ext4", [mp_key], backing=raw)
                stack.append(mnt(dm, "ext4", mid=cur_id, parent=prev_id))
            else:
                src, fstype = rng.choice(nonblock_choices)
                stack.append(mnt(src, fstype, mid=cur_id, parent=prev_id))
            prev_id = cur_id

        top_id = 900
        shuffle_rows = rng.random() < 0.5

        def finalize_stack(items: list[dict]) -> list[dict]:
            if shuffle_rows and len(items) > 1:
                copied = list(items)
                rng.shuffle(copied)
                return copied
            return items

        top_kind = rng.choice([
            "block",
            "btrfs_subvol",
            "luks",
            "nonblock",
            "unknown_dev",
            "multi_mount_top",
            "sys_mount_top",
            "subdir",
        ])

        if top_kind == "block":
            top_dev = "/dev/sdz1"
            devices[top_dev] = dev_info("part", "ext4", [mp_key])
            stack.append(mnt(top_dev, "ext4", mid=top_id, parent=prev_id))
            run_case(
                f"rand-{trial}-block",
                mp_arg,
                {mp_key: finalize_stack(stack)},
                devices,
                expect_rc_zero=True,
                expected_calls=[["unmount", "-b", top_dev]],
            )
        elif top_kind == "btrfs_subvol":
            top_dev = "/dev/sdz1"
            sub = rng.choice(["@vol", "data", "snap 1"])
            devices[top_dev] = dev_info("part", "btrfs", [mp_key])
            stack.append(mnt(f"{top_dev}[/{sub}]", "btrfs", mid=top_id, parent=prev_id))
            run_case(
                f"rand-{trial}-btrfs",
                mp_arg,
                {mp_key: finalize_stack(stack)},
                devices,
                expect_rc_zero=True,
                expected_calls=[["unmount", "-b", top_dev]],
            )
        elif top_kind == "luks":
            raw = "/dev/sdz2"
            dm = "/dev/dm-99"
            devices[raw] = dev_info("part", "crypto_LUKS", [], children=[dm])
            devices[dm] = dev_info("crypt", "ext4", [mp_key], backing=raw)
            stack.append(mnt(dm, "ext4", mid=top_id, parent=prev_id))
            run_case(
                f"rand-{trial}-luks",
                mp_arg,
                {mp_key: finalize_stack(stack)},
                devices,
                expect_rc_zero=True,
                expected_calls=[["unmount", "-b", dm], ["lock", "-b", raw]],
            )
        elif top_kind == "nonblock":
            src, fstype = rng.choice(nonblock_choices)
            stack.append(mnt(src, fstype, mid=top_id, parent=prev_id))
            run_case(
                f"rand-{trial}-nonblock",
                mp_arg,
                {mp_key: finalize_stack(stack)},
                devices,
                expect_rc_zero=False,
                expected_calls=[],
            )
        elif top_kind == "unknown_dev":
            stack.append(mnt("/dev/missing99", "ext4", mid=top_id, parent=prev_id))
            run_case(
                f"rand-{trial}-unknown",
                mp_arg,
                {mp_key: finalize_stack(stack)},
                devices,
                expect_rc_zero=False,
                expected_calls=[],
            )
        elif top_kind == "multi_mount_top":
            top_dev = "/dev/sdz1"
            devices[top_dev] = dev_info("part", "ext4", [mp_key, "/__ROOT__/mnt/second"])
            stack.append(mnt(top_dev, "ext4", mid=top_id, parent=prev_id))
            run_case(
                f"rand-{trial}-multi",
                mp_arg,
                {mp_key: finalize_stack(stack)},
                devices,
                expect_rc_zero=False,
                expected_calls=[],
            )
        elif top_kind == "sys_mount_top":
            top_dev = "/dev/sdz1"
            devices[top_dev] = dev_info("part", "ext4", [mp_key, rng.choice(sys_choices)])
            stack.append(mnt(top_dev, "ext4", mid=top_id, parent=prev_id))
            run_case(
                f"rand-{trial}-sys",
                mp_arg,
                {mp_key: finalize_stack(stack)},
                devices,
                expect_rc_zero=False,
                expected_calls=[],
            )
        else:
            top_dev = "/dev/sdz1"
            devices[top_dev] = dev_info("part", "ext4", [mp_key])
            stack.append(mnt(top_dev, "ext4", mid=top_id, parent=prev_id))
            sub_arg = f"{mp_key}/inside dir"
            run_case(
                f"rand-{trial}-subdir",
                sub_arg,
                {mp_key: finalize_stack(stack)},
                devices,
                create_dirs=[sub_arg],
                expect_rc_zero=False,
                expected_calls=[],
            )


if __name__ == "__main__":
    main()
