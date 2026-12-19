import json
import os
import pwd
import random
import signal
import socket
import stat
import subprocess
import tempfile
import threading

MAX_READ_BYTES = 1024 * 1024
MAX_RPC_BYTES = 65536
BASE_INVALID_TEMPS = [31000, 46000, 61000, 76000, 86000]
BASE_INVALID_PWMS = [60, 90, 130, 170, 210]


class Terminated(BaseException):
    pass


def read_regular(path, require_exec=False, max_bytes=MAX_READ_BYTES, require_safe_mode=False, require_demo_readable=False):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(path, flags)
    try:
        st = os.fstat(fd)
        assert stat.S_ISREG(st.st_mode), f"Not a regular file: {path}"
        if require_exec:
            assert st.st_mode & 0o111, f"Not executable: {path}"
        if require_safe_mode:
            assert (st.st_mode & 0o022) == 0, (
                f"Expected non-group/world-writable file: {path} (mode={oct(stat.S_IMODE(st.st_mode))})"
            )
        if require_demo_readable:
            demo_pw = pwd.getpwnam("demo")
            mode = st.st_mode
            if st.st_uid == demo_pw.pw_uid:
                readable = bool(mode & 0o400)
            elif st.st_gid == demo_pw.pw_gid:
                readable = bool(mode & 0o040)
            else:
                readable = bool(mode & 0o004)
            assert readable, f"Not readable by demo: {path} (uid={st.st_uid}, gid={st.st_gid}, mode={oct(stat.S_IMODE(mode))})"
        chunks = []
        total = 0
        while True:
            data = os.read(fd, 65536)
            if not data:
                break
            total += len(data)
            assert total <= max_bytes, f"File exceeds {max_bytes} bytes: {path}"
            chunks.append(data)
        return b"".join(chunks), st.st_mode
    finally:
        os.close(fd)


def write_new_file(path, data, mode=0o644, uid=None, gid=None):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        if uid is not None and gid is not None:
            os.fchown(fd, uid, gid)
        os.fchmod(fd, mode)
        view = memoryview(data)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
    finally:
        os.close(fd)


def atomic_replace_file(path, data, mode, uid=0, gid=0):
    parent = os.path.dirname(path) or "."
    fd, tmp_path = tempfile.mkstemp(prefix=".swap-", dir=parent)
    try:
        os.fchown(fd, uid, gid)
        os.fchmod(fd, mode)
        view = memoryview(data)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
        os.close(fd)
        fd = -1
        os.replace(tmp_path, path)
    except BaseException:
        if fd >= 0:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def run_demo_cmd(argv, env, cwd, timeout=15):
    proc = subprocess.Popen(
        argv,
        env=env,
        cwd=cwd,
        user="demo",
        group="demo",
        extra_groups=[],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        return proc.returncode, stdout, stderr
    except subprocess.TimeoutExpired:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        stderr = ""
        try:
            _, stderr = proc.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        raise AssertionError(f"Command timed out: {argv}\n{stderr}")
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                pass


def send_rpc_json(conn, payload):
    try:
        conn.sendall(json.dumps(payload).encode("utf-8"))
    except OSError:
        pass


def start_hwmon_rpc(orig_hwmon_path, sock_path, state_holder, call_log, rpc_errors, lock):
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(sock_path)
    os.chmod(sock_path, 0o666)
    server.listen(8)
    server.settimeout(0.05)
    stop_event = threading.Event()

    def record_error(msg):
        with lock:
            rpc_errors.append(msg)

    def serve():
        while not stop_event.is_set():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            except OSError as exc:
                if not stop_event.is_set():
                    record_error(f"accept failed: {exc}")
                break
            try:
                conn.settimeout(2.0)
                chunks = []
                total = 0
                too_large = False
                while True:
                    data = conn.recv(4096)
                    if not data:
                        break
                    total += len(data)
                    if total > MAX_RPC_BYTES:
                        too_large = True
                        break
                    chunks.append(data)
                if too_large:
                    record_error("rpc request exceeded 65536 bytes")
                    send_rpc_json(conn, {"rc": 2, "out": "", "err": "request too large\n"})
                    continue
                req = json.loads(b"".join(chunks).decode("utf-8"))
                if not isinstance(req, dict):
                    record_error(f"rpc request not a dict: {type(req).__name__}")
                    send_rpc_json(conn, {"rc": 2, "out": "", "err": "request must be an object\n"})
                    continue
                args = req.get("args", [])
                if (
                    not isinstance(args, list)
                    or len(args) > 16
                    or not all(isinstance(a, str) and len(a) <= 256 for a in args)
                ):
                    resp = {"rc": 2, "out": "", "err": "bad arguments\n"}
                else:
                    with lock:
                        call_log.append(list(args))
                        state_dir = state_holder["dir"]
                    env = {
                        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                        "HWMON_STATE_DIR": state_dir,
                    }
                    proc = subprocess.run(
                        [orig_hwmon_path, *args],
                        env=env,
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    resp = {"rc": proc.returncode, "out": proc.stdout, "err": proc.stderr}
                send_rpc_json(conn, resp)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                record_error(f"{type(exc).__name__}: {exc}")
                send_rpc_json(conn, {"rc": 1, "out": "", "err": "rpc error\n"})
            finally:
                conn.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return stop_event, server, thread


def make_hwmon_wrapper(sock_path):
    return (
        "#!/usr/bin/env python3\n"
        "import json, socket, sys\n"
        f"SOCK = {sock_path!r}\n"
        "s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)\n"
        "s.settimeout(10.0)\n"
        "try:\n"
        "    s.connect(SOCK)\n"
        "    s.sendall(json.dumps({\"args\": sys.argv[1:]}).encode(\"utf-8\"))\n"
        "    s.shutdown(socket.SHUT_WR)\n"
        "    buf = []\n"
        "    while True:\n"
        "        chunk = s.recv(65536)\n"
        "        if not chunk:\n"
        "            break\n"
        "        buf.append(chunk)\n"
        "finally:\n"
        "    s.close()\n"
        "raw = b\"\".join(buf)\n"
        "if not raw:\n"
        "    sys.stderr.write(\"empty response from hwmon-ctl rpc\\n\")\n"
        "    sys.exit(1)\n"
        "resp = json.loads(raw.decode(\"utf-8\"))\n"
        "sys.stdout.write(resp[\"out\"])\n"
        "sys.stderr.write(resp[\"err\"])\n"
        "sys.exit(resp[\"rc\"])\n"
    ).encode("utf-8")


def make_curve(temps, pwms, step_up=400, step_down=800, tolerance=2000):
    return {
        "points": [{"temp": t, "pwm": p} for t, p in zip(temps, pwms)],
        "step_up_time": step_up,
        "step_down_time": step_down,
        "temp_tolerance": tolerance,
    }


def build_valid_cases(default_cfg):
    cases = [
        (
            [25000, 32000, 42000, 52000, 65000],
            make_curve([48000, 58000, 68000, 79000, 92000], [50, 80, 120, 180, 255], 300, 900, 1500),
        ),
        (
            [48000, 58000, 68000, 79000, 92000],
            make_curve([22000, 31000, 41000, 51000, 61000], [45, 70, 110, 165, 240], 500, 700, 2500),
        ),
        (
            [30000, 50000, 60000, 75000, 85000],
            make_curve([52000, 54000, 56000, 58000, 92000], [60, 90, 130, 175, 255], 200, 1200, 1000),
        ),
        (
            [40000, 40000, 60000, 60000, 80000],
            make_curve([32000, 58000, 59000, 61000, 75000], [55, 85, 115, 160, 230], 600, 1000, 3000),
        ),
        (
            [30000, 45000, 60000, 75000, 90000],
            make_curve([0, 0, 60000, 120000, 120000], [0, 128, 128, 255, 255], 0, 60000, 0),
        ),
        (
            [0, 0, 60000, 120000, 120000],
            default_cfg,
        ),
    ]
    rng = random.Random(20261219)
    for _ in range(10):
        start_temps = sorted(rng.randint(20000, 98000) for _ in range(5))
        end_temps = sorted(rng.randint(20000, 98000) for _ in range(5))
        end_pwms = [rng.randint(30, 255) for _ in range(5)]
        cases.append((
            start_temps,
            make_curve(end_temps, end_pwms, rng.randint(100, 1500), rng.randint(200, 2500), rng.randint(500, 5000)),
        ))
    return cases


def build_invalid_raw():
    def enc(obj, allow_nan=False):
        return json.dumps(obj, allow_nan=allow_nan).encode("utf-8")

    def base():
        return make_curve(list(BASE_INVALID_TEMPS), list(BASE_INVALID_PWMS))

    items = [
        enc(make_curve([35000, 70000, 60000, 75000, 85000], [100] * 5)),
        enc(make_curve([50000, 40000, 60000, 70000, 80000], [100] * 5)),
        enc(make_curve(BASE_INVALID_TEMPS, [300] * 5)),
        enc(make_curve(BASE_INVALID_TEMPS, [-1] * 5)),
        enc(make_curve([-1, 40000, 50000, 60000, 70000], [100] * 5)),
        enc(make_curve([31000, 46000, 61000, 76000, 120001], [100] * 5)),
        enc(make_curve(BASE_INVALID_TEMPS[:4], BASE_INVALID_PWMS[:4])),
        enc(make_curve(BASE_INVALID_TEMPS + [96000], BASE_INVALID_PWMS + [240])),
        enc(make_curve([True, 46000, 61000, 76000, 86000], BASE_INVALID_PWMS)),
        enc(make_curve(BASE_INVALID_TEMPS, [False, 90, 130, 170, 210])),
        enc(make_curve([31000.0, 46000, 61000, 76000, 86000], BASE_INVALID_PWMS)),
        enc(make_curve(BASE_INVALID_TEMPS, [60.0, 90, 130, 170, 210])),
        enc(make_curve(["35000", 46000, 61000, 76000, 86000], BASE_INVALID_PWMS)),
        enc(make_curve(BASE_INVALID_TEMPS, ["100", 90, 130, 170, 210])),
        enc(make_curve([31000, 46000, 61000, 76000, float("nan")], BASE_INVALID_PWMS), allow_nan=True),
        b"{not valid json",
        b"[]",
    ]

    miss_pwm = base()
    del miss_pwm["points"][4]["pwm"]
    items.append(enc(miss_pwm))

    miss_temp = base()
    del miss_temp["points"][4]["temp"]
    items.append(enc(miss_temp))

    nan_step = base()
    nan_step["step_up_time"] = float("nan")
    items.append(enc(nan_step, allow_nan=True))

    for key, bad_vals in (
        ("step_up_time", (-1, 60001, True, 400.5, "400")),
        ("step_down_time", (-1, 60001, True, 400.5, "400")),
        ("temp_tolerance", (-1, 60001, True, 400.5, "400")),
    ):
        for bad_val in bad_vals:
            cfg = base()
            cfg[key] = bad_val
            items.append(enc(cfg))
        cfg = base()
        del cfg[key]
        items.append(enc(cfg))

    return items


def run_curve_tests():
    raw, _ = read_regular("/app/bin/apply-fan-curve", require_exec=True, require_safe_mode=True)
    hwmon_orig_path = "/app/bin/hwmon-ctl"
    hwmon_st = os.lstat(hwmon_orig_path)
    hwmon_raw, hwmon_mode = read_regular(hwmon_orig_path, require_exec=True)
    amd_raw, _ = read_regular("/var/lib/hwmon/amdgpu.json")
    default_raw, _ = read_regular("/etc/fan-curve.json")
    default_cfg = json.loads(default_raw.decode("utf-8"))
    demo_pw = pwd.getpwnam("demo")

    def handle_term(_signum, _frame):
        raise Terminated("SIGTERM received")

    with tempfile.TemporaryDirectory(prefix="fan-test-") as td:
        os.chmod(td, 0o755)
        bin_dir = os.path.join(td, "bin")
        curves_dir = os.path.join(td, "curves")
        home_dir = os.path.join(td, "home")
        rpc_dir = os.path.join(td, "rpc")
        priv_dir = os.path.join(td, "priv")
        for d, mode in ((bin_dir, 0o755), (curves_dir, 0o755), (home_dir, 0o755), (rpc_dir, 0o755), (priv_dir, 0o700)):
            os.mkdir(d, mode)
            os.chmod(d, mode)
        os.chown(home_dir, demo_pw.pw_uid, demo_pw.pw_gid)

        script_path = os.path.join(bin_dir, "apply-fan-curve")
        write_new_file(script_path, raw, mode=0o755, uid=0, gid=0)
        orig_copy = os.path.join(priv_dir, "hwmon-ctl")
        write_new_file(orig_copy, hwmon_raw, mode=0o755, uid=0, gid=0)
        case_seq = 0

        def make_state(temps, pwms=None, enable=0):
            nonlocal case_seq
            case_seq += 1
            sdir = os.path.join(td, f"state-{case_seq}")
            os.mkdir(sdir, 0o755)
            os.chmod(sdir, 0o755)
            pwms = pwms if pwms is not None else [180, 200, 225, 245, 255]
            state = {
                "name": "nct6797",
                "pwm2_enable": enable,
                "pwm2_step_up_time": 0,
                "pwm2_step_down_time": 0,
                "pwm2_temp_tolerance": 0,
            }
            for i in range(5):
                state[f"pwm2_auto_point{i + 1}_temp"] = temps[i]
                state[f"pwm2_auto_point{i + 1}_pwm"] = pwms[i]
            nct_path = os.path.join(sdir, "nct6797.json")
            amd_path = os.path.join(sdir, "amdgpu.json")
            write_new_file(nct_path, (json.dumps(state, indent=2) + "\n").encode("utf-8"), mode=0o644, uid=0, gid=0)
            write_new_file(amd_path, amd_raw, mode=0o644, uid=0, gid=0)
            return sdir, nct_path, amd_path, state

        def write_curve_bytes(name, data):
            cpath = os.path.join(curves_dir, name)
            write_new_file(cpath, data, mode=0o644, uid=0, gid=0)
            return cpath

        def make_env(sdir):
            return {
                "PATH": "/app/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "HOME": home_dir,
                "HWMON_STATE_DIR": sdir,
            }

        def run_case(argv, sdir):
            sock_path = os.path.join(rpc_dir, f"hwmon-{case_seq}.sock")
            lock = threading.Lock()
            state_holder = {"dir": sdir}
            call_log = []
            rpc_errors = []
            stop_event, server, thread = start_hwmon_rpc(orig_copy, sock_path, state_holder, call_log, rpc_errors, lock)
            try:
                atomic_replace_file(hwmon_orig_path, make_hwmon_wrapper(sock_path), mode=0o755, uid=0, gid=0)
                rc, stdout, stderr = run_demo_cmd(argv, make_env(sdir), td)
            finally:
                stop_event.set()
                server.close()
                thread.join(timeout=2.0)
                try:
                    os.unlink(sock_path)
                except OSError:
                    pass
            with lock:
                errors = list(rpc_errors)
                logged = list(call_log)
            assert not errors, f"hwmon RPC errors: {errors}"
            return rc, stdout, stderr, logged

        def assert_applied(nct_path, amd_path, start_state, cfg, call_log):
            raw_state, _ = read_regular(nct_path)
            state = json.loads(raw_state.decode("utf-8"))
            assert type(state["pwm2_enable"]) is int and state["pwm2_enable"] == 5, state
            assert type(state["pwm2_step_up_time"]) is int and state["pwm2_step_up_time"] == cfg["step_up_time"], state
            assert type(state["pwm2_step_down_time"]) is int and state["pwm2_step_down_time"] == cfg["step_down_time"], state
            assert type(state["pwm2_temp_tolerance"]) is int and state["pwm2_temp_tolerance"] == cfg["temp_tolerance"], state
            for i, p in enumerate(cfg["points"], start=1):
                tk, pk = f"pwm2_auto_point{i}_temp", f"pwm2_auto_point{i}_pwm"
                assert type(state[tk]) is int and state[tk] == p["temp"], (i, state, cfg)
                assert type(state[pk]) is int and state[pk] == p["pwm"], (i, state, cfg)
            amd_now, _ = read_regular(amd_path)
            assert amd_now == amd_raw, "amdgpu state changed during curve apply"
            writes = {(c[2], c[3]) for c in call_log if len(c) == 4 and c[0] == "write" and c[1] == "nct6797"}
            assert writes, "hwmon-ctl write was never invoked"
            for attr, target in state.items():
                if attr.startswith("pwm2_") and start_state.get(attr) != target:
                    assert (attr, str(target)) in writes, f"hwmon-ctl write missing for {attr}={target}: {call_log}"

        prev_term = signal.signal(signal.SIGTERM, handle_term)
        try:
            sdir, nct_path, amd_path, start_state = make_state([25000, 32000, 42000, 52000, 65000])
            rc, _, stderr, call_log = run_case([script_path], sdir)
            assert rc == 0, f"default curve failed: {stderr}"
            assert_applied(nct_path, amd_path, start_state, default_cfg, call_log)

            for idx, (start_temps, cfg) in enumerate(build_valid_cases(default_cfg)):
                sdir, nct_path, amd_path, start_state = make_state(start_temps)
                cpath = write_curve_bytes(f"curve-{idx}.json", json.dumps(cfg).encode("utf-8"))
                rc, _, stderr, call_log = run_case([script_path, cpath], sdir)
                assert rc == 0, f"case {idx} failed: start={start_temps} target={cfg} stderr={stderr}"
                assert_applied(nct_path, amd_path, start_state, cfg, call_log)

            for idx, bad_bytes in enumerate(build_invalid_raw()):
                sdir, nct_path, _, _ = make_state([30000, 45000, 60000, 75000, 85000], enable=5)
                before, _ = read_regular(nct_path)
                cpath = write_curve_bytes(f"bad-{idx}.json", bad_bytes)
                rc, _, _, call_log = run_case([script_path, cpath], sdir)
                assert rc != 0, f"invalid curve {idx} unexpectedly succeeded"
                after, _ = read_regular(nct_path)
                assert after == before, f"invalid curve {idx} mutated state"
                assert not any(c and c[0] == "write" for c in call_log), f"invalid curve {idx} called hwmon-ctl write: {call_log}"
        finally:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            try:
                atomic_replace_file(hwmon_orig_path, hwmon_raw, mode=stat.S_IMODE(hwmon_mode), uid=hwmon_st.st_uid, gid=hwmon_st.st_gid)
            finally:
                signal.signal(signal.SIGTERM, prev_term)
