import json
import subprocess
import sys

foreign = [{"owner":"podman","source":"192.0.2.9","extra":[1,2]},
           {"chain":"user-filter"},{"owner":"lens-preview","ingress":"wlan0"}]


def base(flag=False):
    return dict(forwarding=flag, saved=None, rules=foreign, theme="night")


def active(dev, *ips, saved=False):
    rules = [dict(owner="lens", source=ip, ingress=dev, egress=dev,
                  masquerade=True) for ip in ips]
    return dict(base(True), saved=saved, rules=foreign + rules)


def check(initial, steps):
    payload = [initial] + [event for event, expected in steps]
    out = subprocess.check_output([sys.executable, "/app/gateway.py"],
                                  input=json.dumps(payload), text=True, timeout=4)
    got = json.loads(out)
    assert len(got) == len(steps)
    for index, (_, expected) in enumerate(steps):
        assert json.dumps(got[index], sort_keys=True) == json.dumps(expected, sort_keys=True), (
            index, got[index], expected)


def link(dev, addr="192.0.2.7/25", kind="wifi", up=True):
    return dict(dev=dev, addr=addr, kind=kind, up=up)


def route(dev, metric=8, via="192.0.2.1", dst="default"):
    return dict(dev=dev, via=via, metric=metric, dst=dst)


def sample(links, routes, clients):
    return dict(enabled=True, connections=links, routes=routes, clients=clients)


a, b = "192.0.2.9", "192.0.2.100"
home = sample([link("wlan0")], [route("wlan0")],
              [b,a,b,"::1","bad","192.0.2.0","192.0.2.1","192.0.2.7",
               "192.0.2.127","192.0.2.128","192.0.2.129"])
away = sample([link("wlan0","198.51.100.142/28")],
              [route("wlan0",2,"198.51.100.129","0.0.0.0/0")],
              [a,"198.51.100.130","198.51.100.143","198.51.100.128"])
offline = sample([], [], [])
off = dict(home, enabled=False)
check(base(), [])
for prior in (True, False):
    idle = base(prior)
    first = active("wlan0",a,b,saved=prior)
    second = active("wlan0","198.51.100.130",saved=prior)
    check(idle, [(off,idle),(home,first),(home,first),(away,second),
                 (offline,idle),(offline,idle),(home,first),(off,idle)])
    check(first, [(away,second),(dict(home,clients=[]),idle)])
    # Simulate a persisted interleaving of old rules with another app's records.
    mixed = dict(first, rules=first["rules"][-1:] + foreign + first["rules"][-2:-1])
    check(mixed, [(off,idle)])

links = [link("wifi-z"),link("wifi-a"),link("tun0",kind="vpn"),
         link("eth0",kind="ethernet"),link("wlan1",up=False)]
routes = [route("missing",0),route("tun0",1),route("eth0",1),route("wlan1",1),
          route("wifi-z",1,dst="192.0.2.0/25"),route("wifi-z",2,"192.0.2.7"),
          route("wifi-z",3,"192.0.2.127"),route("wifi-z",4,"203.0.113.1"),
          route("wifi-z"),route("wifi-a")]
for order in (routes, routes[::-1]):
    check(base(), [(sample(links,order,[a]),active("wifi-a",a))])
check(base(), [(sample(links, routes+[route("wifi-z",5)], [b]),active("wifi-z",b))])
prefer = sample(links + away["connections"], routes + away["routes"], [a])
check(base(), [(prefer,base())])
for mask in (31,32):
    tiny = sample([link("w","192.0.2.2/"+str(mask))],
                  [route("w",0,"192.0.2.3")], ["192.0.2.2","192.0.2.3"])
    check(active("old",a), [(tiny,base())])
