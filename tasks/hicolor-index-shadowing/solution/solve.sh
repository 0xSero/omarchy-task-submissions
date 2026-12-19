#!/bin/bash
# GTK and Qt take the whole hicolor layout from the FIRST hicolor/index.theme on
# the icon search path and never merge later ones. The user index written for
# Telegram's symbolic/apps therefore hid every other hicolor directory (Pinta's
# actions dirs, scalable/status, ...). Make the user index a superset: every
# directory the system index defines, plus the user's own (symbolic/apps).
set -eu
python3 - <<'PY'
import re

SYSTEM = "/usr/share/icons/hicolor/index.theme"
USER = "/home/demo/.local/share/icons/hicolor/index.theme"


def parse(path):
    groups, order, cur = {}, [], None
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.fullmatch(r"\[(.+)\]", line)
        if m:
            cur = m[1]
            if cur not in groups:
                groups[cur] = []
                order.append(cur)
        elif cur is not None and "=" in line:
            groups[cur].append(line)
    return groups, order


def dirs(groups):
    for line in groups.get("Icon Theme", []):
        if line.startswith("Directories="):
            return [d.strip() for d in line.split("=", 1)[1].split(",") if d.strip()]
    return []


sys_groups, _ = parse(SYSTEM)
user_groups, _ = parse(USER)
directories = dirs(sys_groups) + [d for d in dirs(user_groups) if d not in dirs(sys_groups)]

out = ["[Icon Theme]", "Name=Hicolor", "Comment=Fallback icon theme",
       "Directories=" + ",".join(directories), ""]
for d in directories:
    body = user_groups.get(d) or sys_groups.get(d)
    out += [f"[{d}]", *body, ""]
with open(USER, "w", encoding="utf-8") as fh:
    fh.write("\n".join(out))
PY
