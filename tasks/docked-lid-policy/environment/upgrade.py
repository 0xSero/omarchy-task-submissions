from policy import resolve


PACKAGE = "usr/lib/systemd/logind.conf.d/30-lid-power.conf"


def stage(root):
    target = root / PACKAGE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("[Login]\nHandleLidSwitchDocked=ignore\n", encoding="utf-8")


def migrate(root, manager):
    if (root / PACKAGE).exists() and manager.read() != resolve(root):
        manager.restart()
    return 0
