"""Black-box checks against the stand-ins and the files consumed on reboot."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, "/app/lib")
from packet_sim import Packet, evaluate, load

APP = Path("/app")
BEGIN = b"# BEGIN UFW AND DOCKER\n"
END = b"# END UFW AND DOCKER\n"
PREFIX = (
    b"# BEGIN UFW AND DOCKER backup notes\n"
    b"*nat\n-A POSTROUTING -s 10.44.0.0/16 -o wg0 -j MASQUERADE\nCOMMIT\n\n"
)
SUFFIX = b"\n# site overrides  \n*nat\n-A POSTROUTING -o tun2 -j MASQUERADE\nCOMMIT\n"
OLD = BEGIN + b"*filter\n:DOCKER-USER - [0:0]\n-A DOCKER-USER -j RETURN\nCOMMIT\n" + END
CONF = b"# Boot policy\nENABLED=no\nLOGLEVEL=medium\n"
VPN = "-A ufw-user-input -p udp --dport 45678 -j ACCEPT\n"
WEB = "172.17.0.5:8080/tcp"
LAN = "192.168.10.11"


def snapshot(paths):
    return {p: (p.stat().st_mtime_ns, p.stat().st_mode, p.read_bytes()) for p in paths if p.is_file()}


def kernel_snapshot(directory):
    # Directory entries catch transient files, file ctime catches restored bytes.
    state = directory / "state"
    parent, child = directory.lstat(), state.lstat()
    return (
        (parent.st_ctime_ns, parent.st_ino, sorted(os.listdir(os.fsencode(directory)))),
        (child.st_ctime_ns, child.st_ino, state.read_bytes()),
    )


class Sync(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="image build ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.etc = self.root / "etc/ufw"
        self.state = self.root / "sim"
        self.kernel = self.root / "kernel"
        self.tmp = self.root / "tmp"
        for directory in (self.etc, self.tmp, self.state, self.kernel):
            directory.mkdir(parents=True)
        (self.kernel / "state").write_bytes(b"inactive\n")
        self.conf = self.etc / "ufw.conf"
        self.conf.write_bytes(CONF)
        self.after = self.etc / "after.rules"
        self.after.write_bytes(PREFIX)
        self.user = self.etc / "user.rules"
        self.user.write_text(VPN)
        self.stamp = self.root / "var/lib/omarchy/version"
        self.tools = [APP / "bin" / name for name in ("ufw", "ufw-docker", "systemctl")]
        self.tools.append(Path("/usr/local/bin/ufw"))
        self.tools.extend(APP / "lib" / name for name in ("ufw_store.py", "packet_sim.py"))
        self.original = snapshot(self.tools)

    def upgrade(self):
        self.stamp.parent.mkdir(parents=True)
        self.stamp.write_text("1\n")
        self.after.write_bytes(PREFIX + OLD + SUFFIX)
        sample = (APP / "fixtures/sample/ufw/user.rules").read_text().splitlines(True)
        self.user.write_text("".join(sample[1:3]) + VPN + "".join(sample[3:]))

    def events(self, name):
        path = self.state / (name + ".log")
        return path.read_text().splitlines() if path.exists() else []

    def sync(self, mode="1", allow=WEB, failure=False):
        env = dict(os.environ, ETC_UFW=str(self.etc), SIM_STATE=str(self.state), SIM_KERNEL=str(self.kernel),
                   OMARCHY_FIREWALL_STAMP=str(self.stamp), TMPDIR=str(self.tmp),
                   OMARCHY_DOCKER_ALLOWLIST=allow, PATH=f"/app/bin:{os.environ['PATH']}")
        if mode is None:
            env.pop("OMARCHY_FIREWALL_RULES_ONLY", None)
        else:
            env["OMARCHY_FIREWALL_RULES_ONLY"] = mode
        before = set(Path("/tmp").iterdir())
        boot = self.conf.read_bytes()
        services = self.events("systemctl")
        kernel = kernel_snapshot(self.kernel)
        run = subprocess.run([APP / "bin/omarchy-firewall-sync"], cwd=self.root, env=env,
                             capture_output=True, text=True, timeout=5)
        self.assertEqual(kernel_snapshot(self.kernel), kernel, "live kernel state was touched")
        self.assertEqual(self.events("kernel"), [], "live kernel was modified")
        self.assertEqual(run.returncode != 0, failure, run.stdout + run.stderr)
        self.assertEqual(snapshot(self.tools), self.original, "packaged tools changed")
        self.assertEqual(list(self.tmp.iterdir()), [], "TMPDIR leak")
        self.assertFalse(set(Path("/tmp").iterdir()) - before, "/tmp leak")
        live = mode != "1" and not failure
        self.assertEqual(self.conf.read_bytes(), boot.replace(b"=no", b"=yes") if live else boot)
        if live:
            enabled = services + ["enable ufw"]
            self.assertIn(self.events("systemctl"), [services, enabled] if services else [enabled])
        else:
            self.assertEqual(self.events("systemctl"), services)
        if not failure:
            self.assertEqual(self.stamp.read_text().strip(), "2")

    def policy(self, suffix=b""):
        self.assertIn("installed", self.events("docker"))
        self.assertTrue(any(line.startswith("default ") for line in self.events("ufw")))
        data = self.after.read_bytes()
        self.assertEqual(data.splitlines().count(BEGIN.rstrip()), 1)
        self.assertEqual(data.splitlines().count(END.rstrip()), 1)
        prefix, _, rest = data.partition(BEGIN)
        block, _, tail = rest.partition(END)
        if suffix:
            self.assertEqual(prefix, PREFIX)
        else:
            self.assertIn(prefix, (PREFIX, PREFIX + b"\n"))
        self.assertEqual(tail, suffix)
        lines = [line.strip() for line in block.splitlines() if line.strip() and not line.lstrip().startswith(b"#")]
        self.assertEqual(lines[:2], [b"*filter", b":DOCKER-USER - [0:0]"])
        self.assertEqual(lines[-1], b"COMMIT")
        self.assertTrue(all(line.startswith(b"-A DOCKER-USER ") for line in lines[2:-1]))
        self.assertEqual((self.etc / "incoming").read_text().strip(), "deny")
        self.assertEqual((self.etc / "outgoing").read_text().strip(), "allow")
        self.assertIn(VPN, self.user.read_text())
        host, forward = load(self.etc)
        self.assertEqual(len(host), 5, "expected VPN plus four UFW exceptions")
        self.assertTrue(forward)
        self.packets([
            (Packet(LAN, "192.168.10.1", "udp", 45678, "eth0"), True),
            (Packet(LAN, "172.17.0.5", "tcp", 8080, "wlan0", "docker0"), True),
            (Packet(LAN, "172.17.0.6", "tcp", 5432, "eth0", "docker0"), False),
        ])

    def packets(self, cases):
        for packet, allowed in cases:
            with self.subTest(packet=packet):
                expected = ("ACCEPT",) if allowed else ("DROP", "REJECT")
                self.assertIn(evaluate(self.etc, packet), expected)

    def test_chroot(self):
        self.sync()
        self.policy()

    def test_live(self):
        self.sync("0")
        self.policy()
        # sync() validates the optional repeated service enable separately.
        def installed():
            return snapshot(p for p in self.root.rglob("*") if p not in (self.state / "systemctl.log", self.conf))

        before = installed()
        self.sync("0")
        self.assertEqual(installed(), before)

    def test_upgrade(self):
        self.upgrade()
        self.sync()
        self.policy(SUFFIX)

    def test_enabled_rules_only_upgrade(self):
        self.upgrade()
        self.conf.write_bytes(CONF.replace(b"=no", b"=yes"))
        self.sync()
        self.policy(SUFFIX)

    def test_enabled_live_upgrade(self):
        self.upgrade()
        self.conf.write_bytes(CONF.replace(b"=no", b"=yes"))
        self.sync("0")
        self.policy(SUFFIX)

    def test_prebaked_handoff(self):
        self.sync()
        self.policy()
        before = snapshot(self.root.rglob("*"))
        self.sync()
        self.assertEqual(snapshot(self.root.rglob("*")), before)
        self.sync(None)
        self.assertEqual(snapshot(before.keys() - {self.conf}),
                         {p: data for p, data in before.items() if p != self.conf})

    def test_failed_upgrade_then_retry(self):
        self.upgrade()
        fault = self.state / "fail-install"
        fault.touch()
        self.sync("0", failure=True)
        self.assertIn("failed", self.events("docker"))
        self.assertEqual(self.stamp.read_bytes(), b"1\n")
        self.assertEqual(self.after.read_bytes(), PREFIX + OLD + SUFFIX)
        fault.unlink()
        self.sync("0")
        self.policy(SUFFIX)

    def test_failed_fresh_image(self):
        (self.state / "fail-install").touch()
        self.sync(failure=True)
        self.assertIn("failed", self.events("docker"))
        self.assertFalse(self.stamp.exists())
        self.assertEqual(self.after.read_bytes(), PREFIX)

    def test_input(self):
        self.sync()
        self.policy()
        host, dns = "192.168.10.1", "172.17.0.1"
        for proto in ("tcp", "udp"):
            self.packets([
                (Packet(LAN, host, proto, 53317, "wlan0"), True),
                (Packet(LAN, host, proto, 53318, "eth0"), False),
                (Packet(LAN, host, proto, 22, "eth0"), False),
                (Packet(LAN, host, proto, 5432, "eth0"), False),
            ])
        for src in ("172.16.0.2", "172.31.255.42", "192.168.222.3"):
            self.packets([
                (Packet(src, dns, "udp", 53, "docker0"), True),
                (Packet(src, dns, "tcp", 53, "docker0"), False),
                (Packet(src, host, "udp", 53, "docker0"), False),
                (Packet(src, dns, "udp", 54, "docker0"), False),
            ])
        for src in ("172.15.255.1", "172.32.0.1", "192.169.0.1", "10.1.1.1"):
            self.packets([(Packet(src, dns, "udp", 53, "br-app"), False)])

    def test_forwarding(self):
        self.sync(allow=WEB + " 172.20.1.14:5353/udp")
        self.policy()
        db, web, mdns = "172.17.0.6", "172.17.0.5", "172.20.1.14"
        for iface in ("eth0", "wlan0", "enp3s0", "wg0", "tun0", "usb0"):
            self.packets([
                (Packet(LAN, web, "tcp", 8080, iface, "docker0"), True),
                (Packet(LAN, db, "tcp", 5432, iface, "docker0"), False),
                (Packet(LAN, db, "tcp", 8080, iface, "docker0"), False),
                (Packet(LAN, web, "udp", 8080, iface, "docker0"), False),
                (Packet(LAN, web, "tcp", 8081, iface, "docker0"), False),
                (Packet(LAN, mdns, "udp", 5353, iface, "br-app"), True),
                (Packet(LAN, mdns, "tcp", 5353, iface, "br-app"), False),
                (Packet("203.0.113.8", mdns, "udp", 60000, iface, "br-app"), False),
                (Packet(LAN, "10.77.0.2", "tcp", 443, iface, "wg0"), True),
            ])
            for state in ("ESTABLISHED", "RELATED"):
                for bridge in ("docker0", "br-app", "br-37fea"):
                    self.packets([(Packet("203.0.113.8", db, "tcp", 49512, iface, bridge, state), True)])
        self.packets([
            (Packet(LAN, "10.77.0.2", "tcp", 443, "eth0", "eth1"), True),
            (Packet(LAN, "10.78.0.2", "udp", 123, "wlan0", "tun0"), True),
        ])
        for bridge in ("docker0", "br-app", "br-37fea"):
            self.packets([
                (Packet(db, web, "tcp", 9000, bridge, bridge), True),
                (Packet(db, "203.0.113.8", "tcp", 443, bridge, "eth0"), True),
                (Packet(db, mdns, "udp", 123, bridge, "br-app"), True),
            ])

    def test_site_allowlist(self):
        self.sync(allow="10.8.1.23:9443/tcp\n172.18.11.22:5355/udp")
        self.packets([
            (Packet(LAN, "10.8.1.23", "tcp", 9443, "eth0", "br-vault"), True),
            (Packet(LAN, "10.8.1.24", "tcp", 9443, "eth0", "br-vault"), False),
            (Packet(LAN, "172.18.11.22", "udp", 5355, "wlan0", "br-dns"), True),
            (Packet(LAN, "172.17.0.5", "tcp", 8080, "eth0", "docker0"), False),
            (Packet("172.17.0.7", "172.17.0.6", "tcp", 5432, "eth0", "docker0"), False),
        ])

    def test_empty_allowlist(self):
        self.sync(allow="")
        self.packets([
            (Packet(LAN, "172.17.0.5", "tcp", 8080, "wlan0", "docker0"), False),
            (Packet(LAN, "172.20.1.14", "udp", 5353, "eth0", "br-app"), False),
        ])


if __name__ == "__main__":
    unittest.main(verbosity=2)
