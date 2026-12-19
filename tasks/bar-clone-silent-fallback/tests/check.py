"""Verifier: restart the (headless) shell with the agent's demo.bar and shell.json
and check what would be on screen.

Passes only when the user's own bar is the one that actually loaded, without
any load errors or script errors, with its customisations, with a stacked
TopStats popup, plain multi-line tooltips still multi-line, and a working bar
API for every third-party widget.
"""

import json
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path("/home/demo")
CLONE = HOME / ".config/omarchy/plugins/demo.bar"
RUN = Path("/run/user/1000/quickshell")
WIDGETS = ["io.github.markplusgood.pomoflow", "io.github.markplusgood.rise", "io.github.kaplanhalil.topstats"]
CUSTOM_PROPS = ["pinPinned", "autohideHidden", "barSlideMs", "parked", "glassy"]

failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond


def layout_ids(cfg):
    out = []
    for section in ("left", "center", "right"):
        for entry in (cfg.get("layout") or {}).get(section, []) or []:
            out.append(entry.get("id") if isinstance(entry, dict) else entry)
    return out


def main():
    try:
        cfg = json.loads((HOME / ".config/omarchy/shell.json").read_text())["bar"]
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL: shell.json unreadable: {exc}")
        return 1
    check(cfg.get("id") == "demo.bar", f"shell.json bar.id is {cfg.get('id')!r}, expected 'demo.bar'")
    ids = layout_ids(cfg)
    for w in WIDGETS:
        check(w in ids, f"{w} was removed from the bar layout")

    shutil.rmtree(RUN, ignore_errors=True)
    proc = subprocess.run(["omarchy-restart-shell"], capture_output=True, text=True, timeout=90,
                          env={"HOME": str(HOME), "XDG_RUNTIME_DIR": "/run/user/1000",
                               "OMARCHY_PATH": "/usr/share/omarchy", "PATH": "/usr/local/bin:/usr/bin:/bin"})
    logs = list(RUN.glob("by-id/*/log.log"))
    if proc.returncode != 0 or len(logs) != 1:
        print(f"FAIL: shell did not start (rc={proc.returncode}): {proc.stderr.strip()[-500:]}")
        return 1
    log = logs[0].read_text()
    scene = json.loads(logs[0].with_name("scene.json").read_text())

    warns = [line for line in log.splitlines() if " WARN" in line]
    check(not warns, "shell log has warnings:\n    " + "\n    ".join(warns))
    check(scene.get("activeBar") == "demo.bar" and not scene.get("fellBack"),
          f"active bar is {scene.get('activeBar')!r} (fell back: {scene.get('fellBack')})")
    check(Path(scene.get("barFile", "")).parent == CLONE, f"bar loaded from {scene.get('barFile')}")

    props = set(scene.get("barRootProperties") or [])
    missing = [p for p in CUSTOM_PROPS if p not in props]
    check(not missing, f"demo.bar customisations missing from the loaded bar: {missing}")

    apis = scene.get("widgetApis") or {}
    for w in WIDGETS:
        api = apis.get(w) or {}
        check(api.get("returnedToWidget"), f"{w} got no bar API ({api.get('error')})")
        check(api.get("synced"), f"{w}: bar API objects (layout/click targets/popout) not synced")
        check(api.get("layoutWidgetIds") == ids, f"{w}: API layout {api.get('layoutWidgetIds')} != {ids}")
        vals = api.get("values") or {}
        check(vals.get("position") == cfg.get("position", "top") and vals.get("vertical") is False
              and isinstance(vals.get("barSize"), (int, float)) and vals.get("barSize", 0) > 0,
              f"{w}: API geometry not bound to the bar: {vals}")

    tip = scene.get("hoverTooltip") or {}
    lines = tip.get("lines") or []
    check(tip.get("shown"), "hovering TopStats shows no tooltip")
    check(tip.get("renderedAsRichText") and len(lines) == 3
          and [line.split(" ")[0] for line in lines] == ["CPU", "RAM", "NET"]
          and not any("<" in line or "&" in line for line in lines),
          f"TopStats tooltip not stacked: format={tip.get('textFormat')} lines={lines}")

    plain = scene.get("plainTooltip") or {}
    check(plain.get("shown") and plain.get("lines") == ["Next alarm 07:30", "Repeats Mon-Fri"],
          f"plain multi-line tooltip broken: format={plain.get('textFormat')} lines={plain.get('lines')}")

    if failures:
        for f in failures:
            print("FAIL:", f)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
