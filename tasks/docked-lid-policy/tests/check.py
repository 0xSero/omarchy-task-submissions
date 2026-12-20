from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, "/app")
from machine import Manager, Sample, seed
from policy import replay, resolve
from upgrade import migrate, stage


FOLDER = "systemd/logind.conf.d"
NAME = "30-lid-power.conf"
PACKAGE = Path("usr/lib") / FOLDER / NAME
OLD = {"battery": "suspend", "ac": "suspend", "docked": "ignore"}
NEW = dict(OLD, ac="ignore")


def drop(root, layer, name, text):
    path = root / layer / FOLDER / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def install(root):
    before = snapshot(root)
    stage(root)
    after = snapshot(root)
    assert PACKAGE in after, "Package did not deliver the vendor drop-in"
    before.pop(PACKAGE, None)
    after.pop(PACKAGE)
    assert after == before, "Staging changed files outside the package"


def expect(root, expected):
    before = snapshot(root)
    actual = resolve(root)
    assert actual == expected, f"Disk policy: expected {expected}, got {actual}"
    assert snapshot(root) == before, "Reading policy modified the tree"


def reconcile(root, manager, *, reload=True, reboot=False, pending=False):
    before = snapshot(root)
    manager.reasons.add("other-package")
    start = len(manager.calls)
    result = migrate(root, manager)
    calls = manager.calls[start:]
    assert snapshot(root) == before, "Migration wrote configuration"
    assert result == (75 if pending else 0), f"Wrong migration status: {result}"
    if pending:
        assert not calls, f"Touched the session before packaging finished: {calls}"
    else:
        assert "restart" not in calls, "Restart destroyed the session"
        assert calls.count("reload") == int(reload), f"Wrong reload count: {calls}"
        assert calls.count("request_reboot") == int(reboot), f"Wrong reboot fallback: {calls}"
    expected = {"other-package", "lid-policy"} if reboot else {"other-package"}
    assert manager.reasons == expected, f"Wrong reboot reasons: {manager.reasons}"


def trace(settings, samples, expected):
    saved = settings.copy(), samples.copy()
    actual = replay(settings, samples)
    assert actual == expected, f"{settings}, {samples}: expected {expected}, got {actual}"
    assert (settings, samples) == saved, "Replay changed its inputs"


def precedence(root):
    expect(root, OLD)
    install(root)
    expect(root, NEW)
    drop(root, "etc", "15-sleep.conf", "[Login]\nHandleLidSwitch=hibernate\nHandleLidSwitchDocked=suspend\n")
    install(root)
    expect(root, dict(NEW, battery="hibernate", docked="suspend"))
    drop(root, "etc", "15-sleep.conf", "")
    seed(root)
    drop(root, "usr/lib", NAME, "[Login]\nHandleLidSwitch=ignore\n")
    drop(root, "etc", "20-local.conf", "[Login]\nHandleLidSwitchExternalPower=hibernate\n")
    drop(root, "usr/lib", "10-base.conf", "[Login]\nHandleLidSwitch=hibernate\n")
    drop(root, "run", "10-base.conf", "[Login]\nIdleAction=suspend\n")
    drop(root, "run", "55-port.conf", "[Login]\nHandleLidSwitchDocked=hibernate\n")
    install(root)
    expect(root, dict(NEW, docked="hibernate"))
    drop(root, "run", NAME, "")
    expect(root, dict(OLD, ac="hibernate", docked="hibernate"))
    drop(root, "etc", NAME, "[Login]\nHandleLidSwitchExternalPower=suspend\n")
    drop(root, "usr/lib", "60-port.conf", "[Login]\nHandleLidSwitchDocked=suspend\n")
    expect(root, dict(OLD, docked="suspend"))

    drop(root, "etc", "70-site.conf", """[Login]
 HandleLidSwitchExternalPower =
 HandleLidSwitchDocked =
 HandleLidSwitch = ignore
 HandleLidSwitch = hibernate
 HandleLidSwitch = typo
 # HandleLidSwitch=ignore
 ; HandleLidSwitch=ignore
[Other]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=suspend
""")
    drop(root, "etc", "90-old.conf.bak", "[Login]\nHandleLidSwitch=suspend\n")
    expect(root, dict(OLD, battery="hibernate", ac="hibernate"))
    drop(root, "run", "80-reset.conf", "[Login]\nHandleLidSwitch=\n")
    expect(root, OLD)


def rollout(root):
    seed(root)
    site = dict(OLD, ac="hibernate")
    drop(root, "etc", NAME, "[Login]\nHandleLidSwitchExternalPower=hibernate\n")
    manager = Manager(OLD, site)
    reconcile(root, manager, pending=True)
    install(root)
    expect(root, site)
    reconcile(root, manager)
    reconcile(root, manager, reload=False)
    trace(manager.read(), [Sample(3, True, True)], [(3, "lock"), (3, "hibernate")])

    drop(root, "etc", NAME, "")
    (root / "etc/systemd/logind.conf").write_text("[Login]\nHandleLidSwitch=hibernate\n")
    inherited = dict(site, battery="hibernate")
    expect(root, inherited)
    reconcile(root, Manager(site, inherited))
    reconcile(root, Manager(inherited, None), reload=False)

    drop(root, "etc", "90-admin.conf", "[Login]\nHandleLidSwitchExternalPower=suspend\n")
    install(root)
    explicit = dict(inherited, ac="suspend")
    expect(root, explicit)
    reconcile(root, Manager(inherited, explicit))


def service(root):
    seed(root)
    install(root)
    expect(root, NEW)
    reconcile(root, Manager(None, NEW))
    reconcile(root, Manager(OLD, NEW, accepted=False), reboot=True)
    for observed in (OLD, None, {"ac": "ignore"}, dict(NEW, docked="suspend")):
        reconcile(root, Manager(OLD, observed), reboot=True)
    manager = Manager(dict(NEW, battery="ignore"), NEW)
    reconcile(root, manager)
    settings = manager.read()

    driven = (("DP", True, True), ("DP", True, False))
    tile = (("DP", False, False), ("DP", True, False))
    panel = (("eDP", True, True), ("HDMI", False, True))
    trace(settings, [
        Sample(0, True, True, driven),
        Sample(2, True, True, tile),
        Sample(3, True, True, stay_awake=True),
        Sample(7, True, True, wake=True),
        Sample(37, True, True),
        Sample(43, True, False, driven),
        Sample(44, True, False, tile, stay_awake=True),
    ], [(44, "suspend")])
    trace(settings, [
        Sample(10, True, True, panel),
        Sample(11, True, True),
        Sample(16, False, False),
        Sample(20, True, False, panel),
        Sample(21, False, True),
        Sample(22, True, True),
        Sample(40, True, False, wake=True),
        Sample(69, True, False),
        Sample(70, True, False),
    ], [(10, "lock"), (20, "lock"), (20, "suspend"), (70, "suspend")])
    trace(settings, [Sample(5, True, False, tile)], [(5, "suspend")])
    trace(settings, [
        Sample(10, True, False, wake=True),
        Sample(17, False, False),
        Sample(19, True, False),
        Sample(21, True, False, wake=True),
        Sample(40, True, False),
        Sample(51, True, True),
        Sample(56, True, False),
    ], [(19, "lock"), (56, "suspend")])
    hdmi = (("HDMI", True, True),)
    trace(dict(NEW, docked="hibernate"), [Sample(2, True, True, hdmi)], [(2, "hibernate")])
    trace(OLD, [Sample(1, True, True, driven), Sample(8, True, True)], [(8, "suspend")])


for scenario in (precedence, rollout, service):
    with TemporaryDirectory(prefix="lid fixture ") as directory:
        scenario(Path(directory))
