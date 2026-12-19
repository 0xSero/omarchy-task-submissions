"""Tiny evaluator for ufw's inbound filtering, used by the simulated network.

Reads /etc/ufw/ufw.conf (ENABLED), /etc/default/ufw (DEFAULT_INPUT_POLICY)
and the user rules in /etc/ufw/user.rules (IPv4) or /etc/ufw/user6.rules
(IPv6). User rules are iptables-restore lines in the `ufw-user-input` /
`ufw6-user-input` chains; the first matching rule decides, otherwise the
default input policy applies. ($UFW_ROOT prefixes all paths, for testing.)
"""

import ipaddress
import os
import re
import shlex

ROOT = os.environ.get("UFW_ROOT", "")


def _path(p):
    return ROOT + p


def read_kv(path):
    out = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip().strip('"').strip("'")
    except FileNotFoundError:
        pass
    return out


def enabled():
    return read_kv(_path("/etc/ufw/ufw.conf")).get("ENABLED", "no").lower() == "yes"


def default_input_policy():
    return read_kv(_path("/etc/default/ufw")).get("DEFAULT_INPUT_POLICY", "DROP").upper()


def _ports(spec):
    out = []
    for part in spec.split(","):
        if ":" in part:
            lo, hi = part.split(":", 1)
            out.append((int(lo), int(hi)))
        else:
            out.append((int(part), int(part)))
    return out


def parse_rule(line):
    """Parse one `-A ufw-user-input ...` line into a dict of match fields."""
    toks = shlex.split(line)
    if len(toks) < 2 or toks[0] not in ("-A", "-I"):
        raise ValueError(f"not a rule: {line}")
    rule = {"chain": toks[1], "line": line.strip()}
    i = 2
    if toks[0] == "-I" and i < len(toks) and toks[i].isdigit():
        i += 1
    while i < len(toks):
        t = toks[i]
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if t in ("-p", "--protocol"):
            rule["proto"] = nxt.lower(); i += 2
        elif t in ("-s", "--source", "--src"):
            rule["src"] = [ipaddress.ip_network(x, strict=False) for x in nxt.split(",")]; i += 2
        elif t in ("-d", "--destination", "--dst"):
            rule["dst"] = [ipaddress.ip_network(x, strict=False) for x in nxt.split(",")]; i += 2
        elif t in ("-i", "--in-interface"):
            rule["iface"] = nxt; i += 2
        elif t in ("--dport", "--destination-port", "--dports", "--destination-ports"):
            rule["dport"] = _ports(nxt); i += 2
        elif t in ("--sport", "--source-port", "--sports", "--source-ports"):
            rule["sport"] = _ports(nxt); i += 2
        elif t == "-m":
            i += 2  # match module name (tcp, udp, multiport, comment, conntrack)
        elif t == "--comment":
            i += 2
        elif t in ("--ctstate", "--state"):
            rule["ctstate"] = nxt.upper().split(","); i += 2
        elif t in ("-j", "--jump"):
            rule["target"] = nxt; i += 2
        else:
            raise ValueError(f"unsupported option {t!r} in: {line.strip()}")
    if "target" not in rule:
        raise ValueError(f"rule has no target: {line.strip()}")
    return rule


def load_rules(v6=False):
    path = _path("/etc/ufw/user6.rules" if v6 else "/etc/ufw/user.rules")
    chain = "ufw6-user-input" if v6 else "ufw-user-input"
    rules = []
    try:
        with open(path) as f:
            text = f.read()
    except FileNotFoundError:
        return rules
    for line in text.splitlines():
        s = line.strip()
        if re.match(r"^-[AI]\s+" + re.escape(chain) + r"\s", s):
            rules.append(parse_rule(s))
    return rules


def _port_in(port, ranges):
    return any(lo <= port <= hi for lo, hi in ranges)


def matches(rule, src, dst, proto, dport, iface):
    if "proto" in rule and rule["proto"] not in ("all", proto):
        return False
    if "dport" in rule and (dport is None or not _port_in(dport, rule["dport"])):
        return False
    if "sport" in rule:
        return False  # the simulated clients use ephemeral source ports
    if "src" in rule and not any(src in n for n in rule["src"] if n.version == src.version):
        return False
    if "dst" in rule and not any(dst in n for n in rule["dst"] if n.version == dst.version):
        return False
    if "iface" in rule:
        pat = rule["iface"]
        if pat.endswith("+"):
            if not iface.startswith(pat[:-1]):
                return False
        elif pat != iface:
            return False
    if "ctstate" in rule and "NEW" not in rule["ctstate"]:
        return False
    return True


TARGETS = {"ACCEPT": "ACCEPT", "DROP": "DROP", "REJECT": "REJECT",
           "ufw-user-limit": "ACCEPT", "ufw-user-limit-accept": "ACCEPT",
           "ufw6-user-limit": "ACCEPT", "ufw6-user-limit-accept": "ACCEPT"}


def evaluate(src, dst, proto, dport, iface):
    """Verdict for a new inbound connection: (verdict, matching rule line or None)."""
    src = ipaddress.ip_address(src)
    dst = ipaddress.ip_address(dst)
    if not enabled():
        return "ACCEPT", None
    for rule in load_rules(v6=src.version == 6):
        if matches(rule, src, dst, proto, dport, iface):
            target = rule["target"]
            if target in ("RETURN", "LOG"):
                continue
            return TARGETS.get(target, "DROP"), rule["line"]
    return default_input_policy(), None
