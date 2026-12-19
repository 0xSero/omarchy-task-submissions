"""Read-only IPv4 model of host INPUT and post-DNAT Docker forwarding."""
from dataclasses import dataclass
from ipaddress import ip_address, ip_network


@dataclass(frozen=True)
class Packet:
    src: str
    dst: str
    proto: str
    port: int
    incoming: str
    outgoing: str = ""  # empty for traffic to this host
    state: str = "NEW"


def interface(pattern, name):
    return name.startswith(pattern[:-1]) if pattern.endswith("+") else name == pattern


def parse(line, chain):
    words = line.split()
    if words[:2] != ["-A", chain] or len(words) % 2:
        raise ValueError(f"bad rule: {line}")
    opts = {}
    for key, value in zip(words[2::2], words[3::2]):
        if key == "-m" and value in ("conntrack", "state", "tcp", "udp"):
            continue
        if key not in ("-s", "-d", "-p", "--dport", "-i", "-o", "--ctstate", "--state", "-j") or key in opts:
            raise ValueError(f"unsupported option in {line}")
        opts[key] = value
    if opts.get("-j") not in ("ACCEPT", "RETURN", "DROP", "REJECT"):
        raise ValueError(f"bad target in {line}")
    if "--dport" in opts and opts.get("-p") not in ("tcp", "udp"):
        raise ValueError(f"missing transport in {line}")
    return opts


def matches(rule, packet):
    return (
        ip_address(packet.src) in ip_network(rule.get("-s", "0.0.0.0/0"), strict=False)
        and ip_address(packet.dst) in ip_network(rule.get("-d", "0.0.0.0/0"), strict=False)
        and interface(rule.get("-i", "+"), packet.incoming)
        and interface(rule.get("-o", "+"), packet.outgoing)
        and rule.get("-p", packet.proto) == packet.proto
        and int(rule.get("--dport", packet.port)) == packet.port
        and packet.state in rule.get("--ctstate", rule.get("--state", packet.state)).split(",")
    )


def load(etc):
    """Return parsed INPUT and DOCKER-USER chains in file order."""
    host, forward = [], []
    for line in (etc / "user.rules").read_text().splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            host.append(parse(line, "ufw-user-input"))
    for line in (etc / "after.rules").read_text().splitlines():
        if line.split()[:2] == ["-A", "DOCKER-USER"]:
            forward.append(parse(line, "DOCKER-USER"))
    return host, forward


def evaluate(etc, packet):
    host, forward = load(etc)
    for rule in forward if packet.outgoing else host:
        if matches(rule, packet):
            if rule["-j"] == "RETURN":
                break
            return rule["-j"]
    # Model Docker's later ACCEPT for published services and bridge traffic.
    if packet.outgoing:
        return "ACCEPT"
    return {"allow": "ACCEPT", "deny": "DROP"}[(etc / "incoming").read_text().strip()]
