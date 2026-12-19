import json
import os
import socket
import struct
import threading
from pathlib import Path

MAX_CLIP_BYTES = 64 * 1024 * 1024


def parse_wl_mime(args):
    mime = None
    is_list = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            break
        if arg in ("--list-types", "-l"):
            is_list = True
            i += 1
            continue
        if arg in ("--type", "-t"):
            if i + 1 >= len(args):
                return None, False, False
            mime = args[i + 1]
            i += 2
            continue
        if arg.startswith("--type="):
            mime = arg.split("=", 1)[1]
            i += 1
            continue
        if arg.startswith("-t") and len(arg) > 2:
            mime = arg[3:] if arg.startswith("-t=") else arg[2:]
            i += 1
            continue
        i += 1
    return mime, is_list, True


def parse_xclip_args(args):
    sel = None
    mime = None
    is_out = False
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            break
        if arg in ("-o", "-out"):
            is_out = True
            i += 1
            continue
        if arg == "-selection":
            if i + 1 >= len(args):
                return None, None, False, False
            sel = args[i + 1]
            i += 2
            continue
        if arg.startswith("-selection="):
            sel = arg.split("=", 1)[1]
            i += 1
            continue
        if arg == "-t":
            if i + 1 >= len(args):
                return None, None, False, False
            mime = args[i + 1]
            i += 2
            continue
        if arg.startswith("-t") and len(arg) > 2:
            mime = arg[3:] if arg.startswith("-t=") else arg[2:]
            i += 1
            continue
        i += 1
    return sel, mime, is_out, True


def _handle_clip_rpc(tool, args, wayland_display, display, clip_dir):
    if tool == "wl-paste":
        if not wayland_display:
            return 1, b"", "WAYLAND_DISPLAY is not set\n"
        if (clip_dir / "wayland_unavailable").exists():
            return 1, b"", "Failed to connect to Wayland display\n"
        tp = clip_dir / "wl_types"
        if not tp.exists():
            tp = clip_dir / "types"
        mime, is_list, ok = parse_wl_mime(args)
        if not ok:
            return 1, b"", ""
        if is_list:
            return (0, tp.read_bytes(), "") if tp.exists() else (1, b"", "")
        if mime == "image/png":
            if tp.exists() and "image/png" not in tp.read_text(encoding="utf-8").split():
                return 1, b"", ""
            ip = clip_dir / "wl_image.png"
            if not ip.exists():
                ip = clip_dir / "image.png"
            return (0, ip.read_bytes(), "") if ip.exists() else (1, b"", "")
        if mime is None or mime.startswith("text/"):
            txt = clip_dir / "text.txt"
            return (0, txt.read_bytes(), "") if txt.exists() else (1, b"", "")
        return 1, b"", ""
    if tool == "xclip":
        if not display:
            return 1, b"", "Error: Can't open display\n"
        if (clip_dir / "x11_unavailable").exists():
            return 1, b"", "Error: X11 clipboard unavailable\n"
        sel, mime, is_out, ok = parse_xclip_args(args)
        if not ok or not is_out or sel != "clipboard":
            return 1, b"", ""
        if mime is None:
            mime = "text/plain"
        tp = clip_dir / "xclip_types"
        if not tp.exists():
            tp = clip_dir / "types"
        if mime == "TARGETS":
            return (0, tp.read_bytes(), "") if tp.exists() else (1, b"", "")
        if mime == "image/png":
            if tp.exists() and "image/png" not in tp.read_text(encoding="utf-8").split():
                return 1, b"", ""
            ip = clip_dir / "xclip_image.png"
            if not ip.exists():
                ip = clip_dir / "image.png"
            return (0, ip.read_bytes(), "") if ip.exists() else (1, b"", "")
        if mime.startswith("text/") or mime == "UTF8_STRING":
            txt = clip_dir / "text.txt"
            return (0, txt.read_bytes(), "") if txt.exists() else (1, b"", "")
        return 1, b"", ""
    return 1, b"", ""


def start_clip_log_server(sock_path, clip_dir, bin_dir, expected_uid, expected_gid, expected_py):
    events = []
    rpc_errors = []
    lock = threading.Lock()
    stop = threading.Event()
    expected_bin = Path(os.path.realpath(bin_dir))
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(sock_path))
    os.chown(sock_path, 0, expected_gid)
    os.chmod(sock_path, 0o660)
    srv.listen(16)
    srv.settimeout(0.2)

    def send_reply(conn, rc, data, stderr):
        hdr = json.dumps({"rc": rc, "len": len(data), "stderr": stderr}).encode("utf-8") + b"\n"
        conn.sendall(hdr)
        if data:
            conn.sendall(data)

    def loop():
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError as exc:
                if not stop.is_set():
                    with lock:
                        rpc_errors.append(f"accept: {exc!r}")
                break
            try:
                conn.settimeout(5.0)
                creds = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
                pid, uid, _ = struct.unpack("3i", creds)
                if uid != expected_uid:
                    send_reply(conn, 1, b"", "")
                    continue
                raw = b""
                while b"\n" not in raw and len(raw) < 16384:
                    ch = conn.recv(4096)
                    if not ch:
                        break
                    raw += ch
                if not raw or b"\n" not in raw:
                    with lock:
                        rpc_errors.append(f"short request from pid={pid}")
                    continue
                req = json.loads(raw.split(b"\n", 1)[0].decode("utf-8"))
                if not isinstance(req, dict):
                    send_reply(conn, 1, b"", "")
                    continue
                tool = req.get("tool")
                args = req.get("args")
                wl_disp = req.get("wayland_display")
                disp = req.get("display")
                if not (isinstance(tool, str) and tool in ("wl-paste", "xclip") and isinstance(args, list)
                        and all(isinstance(a, str) for a in args) and isinstance(wl_disp, str) and isinstance(disp, str)):
                    send_reply(conn, 1, b"", "")
                    continue
                try:
                    cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
                except (FileNotFoundError, ProcessLookupError, PermissionError):
                    continue
                exe = None
                try:
                    exe = os.readlink(f"/proc/{pid}/exe")
                except (FileNotFoundError, ProcessLookupError):
                    continue
                except PermissionError:
                    exe = None
                parts = [p.decode("utf-8", errors="replace") for p in cmdline.split(b"\x00") if p]
                exe_ok = (exe == expected_py) if exe is not None else (len(parts) >= 1 and os.path.realpath(parts[0]) == expected_py)
                if not exe_ok or len(parts) < 3 or parts[1] != "-I" or os.path.realpath(parts[2]) != str(expected_bin / tool):
                    send_reply(conn, 1, b"", "")
                    continue
                with lock:
                    events.append((tool, args))
                rc, data, stderr = _handle_clip_rpc(tool, args, wl_disp, disp, clip_dir)
                send_reply(conn, rc, data, stderr)
            except Exception as exc:
                with lock:
                    rpc_errors.append(repr(exc))
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    thread = threading.Thread(target=loop, daemon=True)
    thread.start()

    def close():
        stop.set()
        try:
            srv.close()
        except OSError:
            pass
        thread.join(timeout=2.0)

    return events, lock, rpc_errors, close


def write_mock_bins(bin_dir, sock_path, py_exe):
    script = f"""#!{py_exe} -I
import json, os, socket, sys
from pathlib import Path
SOCK_PATH = {str(sock_path)!r}
MAX_BYTES = {MAX_CLIP_BYTES}
def report(tool, args):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(5.0)
    try:
        s.connect(SOCK_PATH)
        req = json.dumps({{
            "tool": tool,
            "args": args,
            "wayland_display": os.environ.get("WAYLAND_DISPLAY", ""),
            "display": os.environ.get("DISPLAY", ""),
        }}).encode("utf-8") + b"\\n"
        s.sendall(req)
        raw = b""
        while b"\\n" not in raw and len(raw) < 16384:
            ch = s.recv(4096)
            if not ch:
                return 1, b"", ""
            raw += ch
        hdr_raw, rest = raw.split(b"\\n", 1)
        hdr = json.loads(hdr_raw.decode("utf-8"))
        need = int(hdr["len"])
        if need < 0 or need > MAX_BYTES:
            return 1, b"", ""
        buf = bytearray(rest)
        while len(buf) < need:
            ch = s.recv(min(65536, need - len(buf)))
            if not ch:
                return 1, b"", ""
            buf.extend(ch)
        return int(hdr["rc"]), bytes(buf[:need]), str(hdr.get("stderr", ""))
    except OSError:
        return 1, b"", ""
    finally:
        s.close()
tool = Path(sys.argv[0]).name
rc, data, err = report(tool, sys.argv[1:])
if err:
    sys.stderr.write(err)
    sys.stderr.flush()
if data:
    sys.stdout.buffer.write(data)
    sys.stdout.buffer.flush()
raise SystemExit(rc)
"""
    for name in ("wl-paste", "xclip"):
        p = bin_dir / name
        p.write_text(script, encoding="utf-8")
        os.chmod(p, 0o755)
