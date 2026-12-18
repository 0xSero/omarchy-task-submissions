"""Separate, offline verifier for captive portal + Tailscale exit node (PR #16186)."""

import json
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

PORTAL = "/app/omarchy/bin/omarchy-network-captive-portal"
MIGRATION = "/app/omarchy/migrations/1792507034.sh"
TS_SOCK = Path("/var/run/tailscale/tailscaled.sock")
WORK = Path("/logs/verifier/cases")
URL = "http://ping.omacom.io/nm-check.txt"


class TailscaleMockServer:
    """Minimal HTTP-over-UNIX-socket server mocking tailscaled localapi."""

    def __init__(self, calls_log: Path, fail_restore: bool = False):
        self.calls_log = calls_log
        self.fail_restore = fail_restore
        self.toggles: list[str] = []
        self._stop = threading.Event()
        TS_SOCK.parent.mkdir(parents=True, exist_ok=True)
        if TS_SOCK.exists():
            TS_SOCK.unlink()
        self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._srv.bind(str(TS_SOCK))
        self._srv.listen(8)
        self._srv.settimeout(0.1)
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                raw = conn.recv(4096).decode(errors="replace")
                first_line = raw.splitlines()[0] if raw else ""
                parts = first_line.split()
                method = parts[0] if len(parts) > 0 else ""
                target = parts[1] if len(parts) > 1 else ""
                parsed = urlparse(target)
                qs = parse_qs(parsed.query)
                if method == "POST" and parsed.path == "/localapi/v0/set-use-exit-node-enabled":
                    enabled = qs.get("enabled", [""])[0]
                    self.toggles.append(enabled)
                    with open(self.calls_log, "a") as f:
                        f.write(f"tailscale-api enabled={enabled}\n")
                    if enabled == "true" and self.fail_restore:
                        conn.sendall(b"HTTP/1.1 500 Internal Server Error\r\nContent-Length: 4\r\n\r\nfail")
                    else:
                        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\n{}")
                else:
                    conn.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
            finally:
                conn.close()

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)
        try:
            self._srv.close()
        except OSError:
            pass
        if TS_SOCK.exists():
            TS_SOCK.unlink()


class Case:
    def __init__(self, name: str, fail_restore: bool = False):
        self.name = name
        self.dir = WORK / name
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.dir.mkdir(parents=True)
        self.runtime = self.dir / "run"
        self.runtime.mkdir()
        self.calls_log = self.dir / "calls.log"
        self.calls_log.write_text("")
        self.conn_file = self.dir / "conn.txt"
        self.clients_file = self.dir / "clients.json"
        self.clients_file.write_text(json.dumps([{"class": "chrome-ping.omacom.io__nm-check.txt"}]))
        self.ts = TailscaleMockServer(self.calls_log, fail_restore=fail_restore)

    def set_connectivity(self, states: list[str]) -> None:
        self.conn_file.write_text("".join(f"{s}\n" for s in states))

    def env(self, extra: dict | None = None) -> dict:
        e = {
            "HOME": "/home/demo",
            "OMARCHY_PATH": "/app/omarchy",
            "XDG_RUNTIME_DIR": str(self.runtime),
            "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin",
            "CP_CALLS_LOG": str(self.calls_log),
            "CP_CONN_FILE": str(self.conn_file),
            "CP_CLIENTS_FILE": str(self.clients_file),
            "LANG": "de_DE.UTF-8",
            "LC_ALL": "de_DE.UTF-8",
        }
        if extra:
            e.update(extra)
        return e

    def calls(self) -> list[str]:
        return [l for l in self.calls_log.read_text().splitlines() if l.strip()]

    def close(self) -> None:
        self.ts.close()


def test_active_exit_node_full_lifecycle() -> None:
    c = Case("active-exit-node-lifecycle")
    try:
        c.set_connectivity(["portal", "full"])
        res = subprocess.run(
            [PORTAL, URL],
            env=c.env({"CP_TAILSCALE_ACTIVE": "1"}),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15.0,
        )
        assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
        assert c.ts.toggles == ["false", "true"], f"{c.name}: expected [false, true], got {c.ts.toggles}"
        lines = c.calls()
        idx_pause = lines.index("tailscale-api enabled=false")
        idx_webapp = next(i for i, l in enumerate(lines) if l == f"webapp {URL}")
        idx_restore = lines.index("tailscale-api enabled=true")
        assert idx_pause < idx_webapp < idx_restore, f"{c.name}: bad ordering: {lines}"
        assert any("hl.dsp.window.close" in l and "chrome-ping[.]omacom[.]io__" in l for l in lines), (
            f"{c.name}: portal window not closed via hyprctl: {lines}"
        )
        assert any(l.startswith("notify ") for l in lines), f"{c.name}: expected notifications"
        print(f"PASS {c.name}")
    finally:
        c.close()


def test_launcher_failure_restores_exit_node() -> None:
    c = Case("launcher-failure-restores")
    try:
        c.set_connectivity(["portal"])
        res = subprocess.run(
            [PORTAL, URL],
            env=c.env({"CP_TAILSCALE_ACTIVE": "1", "CP_WEBAPP_FAIL": "1"}),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15.0,
        )
        assert res.returncode != 0, f"{c.name}: expected non-zero rc when launcher fails"
        assert c.ts.toggles == ["false", "true"], (
            f"{c.name}: exit node must be restored on launcher failure: {c.ts.toggles}"
        )
        print(f"PASS {c.name}")
    finally:
        c.close()


def test_sigterm_restores_exit_node() -> None:
    c = Case("sigterm-restores")
    try:
        c.set_connectivity(["portal"])
        proc = subprocess.Popen(
            [PORTAL, URL],
            env=c.env({"CP_TAILSCALE_ACTIVE": "1"}),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and "false" not in c.ts.toggles:
            time.sleep(0.05)
        assert c.ts.toggles == ["false"], f"{c.name}: never paused exit node"

        proc.terminate()
        rc = proc.wait(timeout=5.0)
        assert rc != 0
        assert c.ts.toggles == ["false", "true"], (
            f"{c.name}: exit node not restored after SIGTERM: {c.ts.toggles}"
        )
        print(f"PASS {c.name}")
    finally:
        c.close()


def test_no_exit_node_never_calls_localapi() -> None:
    c = Case("no-exit-node")
    try:
        c.set_connectivity(["full"])
        res = subprocess.run(
            [PORTAL, URL],
            env=c.env({"CP_TAILSCALE_ACTIVE": "0"}),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15.0,
        )
        assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
        assert c.ts.toggles == [], f"{c.name}: touched tailscale localapi with no active exit node: {c.ts.toggles}"
        assert any(l == f"webapp {URL}" for l in c.calls())
        print(f"PASS {c.name}")
    finally:
        c.close()


def test_concurrent_second_click_reopens_without_double_toggle() -> None:
    c = Case("concurrent-second-click")
    try:
        c.set_connectivity(["portal"])
        first = subprocess.Popen(
            [PORTAL, URL],
            env=c.env({"CP_TAILSCALE_ACTIVE": "1"}),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline and "false" not in c.ts.toggles:
                time.sleep(0.05)
            assert c.ts.toggles == ["false"]

            # Second click while first is waiting
            second = subprocess.run(
                [PORTAL, URL],
                env=c.env({"CP_TAILSCALE_ACTIVE": "1"}),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=5.0,
            )
            assert second.returncode == 0, f"{c.name}: second click rc={second.returncode}"
            assert c.ts.toggles == ["false"], (
                f"{c.name}: second click double-toggled Tailscale: {c.ts.toggles}"
            )
            dl2 = time.monotonic() + 2.0
            while time.monotonic() < dl2:
                webapp_calls = [l for l in c.calls() if l == f"webapp {URL}"]
                if len(webapp_calls) >= 2:
                    break
                time.sleep(0.05)
            assert len(webapp_calls) >= 2, f"{c.name}: second click did not reopen portal window: {c.calls()}"

            # Now sign-in completes
            c.set_connectivity(["full"])
            rc1 = first.wait(timeout=10.0)
            assert rc1 == 0
            assert c.ts.toggles == ["false", "true"], f"{c.name}: expected single pause/restore: {c.ts.toggles}"
            print(f"PASS {c.name}")
        finally:
            if first.poll() is None:
                first.kill()
                first.wait()
    finally:
        c.close()


def test_restore_failure_sends_critical_notification() -> None:
    c = Case("restore-failure-critical", fail_restore=True)
    try:
        c.set_connectivity(["full"])
        res = subprocess.run(
            [PORTAL, URL],
            env=c.env({"CP_TAILSCALE_ACTIVE": "1"}),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=15.0,
        )
        assert res.returncode == 0, f"{c.name}: rc={res.returncode} stderr={res.stderr}"
        assert c.ts.toggles == ["false", "true"]
        lines = c.calls()
        assert any(l.startswith("notify ") and "-u critical" in l for l in lines), (
            f"{c.name}: missing critical notification on restore failure: {lines}"
        )
        print(f"PASS {c.name}")
    finally:
        c.close()


def test_migration_nm_reload() -> None:
    # 1. NM active + reload succeeds -> exits 0 and reloads
    c = Case("mig-nm-active-ok")
    try:
        res = subprocess.run(
            ["/bin/bash", MIGRATION],
            env=c.env({"CP_NM_ACTIVE": "1", "CP_NMCLI_RELOAD_FAIL": "0"}),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10.0,
        )
        assert res.returncode == 0
        assert "nmcli reload" in c.calls()
        print(f"PASS {c.name}")
    finally:
        c.close()

    # 2. NM active + reload fails -> exits non-zero (stays pending!)
    c = Case("mig-nm-active-fail")
    try:
        res = subprocess.run(
            ["/bin/bash", MIGRATION],
            env=c.env({"CP_NM_ACTIVE": "1", "CP_NMCLI_RELOAD_FAIL": "1"}),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10.0,
        )
        assert res.returncode != 0, f"{c.name}: swallowed nmcli reload failure!"
        print(f"PASS {c.name}")
    finally:
        c.close()

    # 3. NM inactive -> exits 0 without calling nmcli reload
    c = Case("mig-nm-inactive")
    try:
        res = subprocess.run(
            ["/bin/bash", MIGRATION],
            env=c.env({"CP_NM_ACTIVE": "0", "CP_NMCLI_RELOAD_FAIL": "1"}),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10.0,
        )
        assert res.returncode == 0, f"{c.name}: failed when NetworkManager is inactive"
        assert "nmcli reload" not in c.calls(), f"{c.name}: called nmcli reload while NM inactive"
        print(f"PASS {c.name}")
    finally:
        c.close()


def main() -> None:
    for p in (PORTAL, MIGRATION):
        assert Path(p).is_file(), f"Missing {p}"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    test_active_exit_node_full_lifecycle()
    test_launcher_failure_restores_exit_node()
    test_sigterm_restores_exit_node()
    test_no_exit_node_never_calls_localapi()
    test_concurrent_second_click_reopens_without_double_toggle()
    test_restore_failure_sends_critical_notification()
    test_migration_nm_reload()
    print("all checks passed")


if __name__ == "__main__":
    main()
