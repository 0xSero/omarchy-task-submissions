import sys
from copy import deepcopy

sys.path.insert(0, "/app")
from preflight import ready
from transaction import targets


def row(repo, name, *deps, version="1:7.3.6-15"):
    return dict(repo=repo, name=name, version=version, depends=list(deps))


def check(rows, kernels, expected, dkms=False):
    before = deepcopy((rows, kernels))
    for stage in (targets, ready, targets):
        want = expected is not None if stage is ready else expected
        got = stage(rows, kernels, dkms)
        assert got == want and type(got) is type(want), (stage.__name__, got, want)
        assert (rows, kernels) == before, "Changed sync or installed state"


arch, custom = "linux", "linux-omarchy"
a, b = "nvidia-open", "linux-omarchy-nvidia-open"
both = {custom: "1:7.3.6-15", arch: "7.3.6.arch1-2"}
old = row("extra", "nvidia-utils", version="620.73.04-1")
ak = "linux=7.3.6.arch1-2"
ck = "linux-omarchy=1:7.3.6-15"
stale = row("extra", a, ak, "nvidia-utils=620.73.04")
check([], both, [], True)
check([], {}, [])
for version in ("620.85.02", "2:625.0-rc1"):
    pin = "nvidia-utils=" + version
    utils = row("stable", "nvidia-utils", version=version + "-2")
    native = row("stable", b, ck, pin)
    good = row("overlay", a, "glibc", pin, ak)
    other = row("backup", a, ak, pin)
    base = [utils, old, stale, native]
    check(base, both, None)
    check(base, both, [], True)
    check(base, {custom: both[custom]}, ["stable/" + b])
    check([native, good], both, None)
    check([utils, good], both, None)
    check([old, utils, stale, good], {arch: both[arch]}, ["extra/" + a])
    check(base + [good, other], both, ["stable/" + b, "overlay/" + a])
    check(base + [other, good], dict(reversed(both.items())),
          ["backup/" + a, "stable/" + b])
    check([good, native, utils], both, ["stable/" + b, "overlay/" + a])
    for bad in [(ak, pin + "0"), (ak + "0", pin), (ck, pin),
                (ak, pin.replace("=", ">=")), (pin,), (ak,)]:
        wrong = row("testing", a, *bad)
        check(base + [wrong], both, None)
        check(base + [wrong, good], both, ["stable/" + b, "overlay/" + a])
