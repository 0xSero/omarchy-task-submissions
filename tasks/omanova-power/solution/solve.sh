#!/bin/bash
set -eu
cat > /app/policy.py <<'PY'
import re


def rate(options, supplies):
    normal = options.get("frameRate")
    limit = options.get("batteryRate")
    if type(normal) is not int or normal not in (0, 5, 15, 30):
        normal = 30
    if type(limit) is not int or limit not in (-1, 0, 5):
        limit = 5
    discharging = any(s.get("type") == "Battery" and s.get("scope") != "Device"
                      and s.get("status") == "Discharging" for s in supplies)
    return min(normal, limit) if discharging and limit >= 0 else normal


def sleeping(output, monitors, previous):
    rows = [m for m in monitors or [] if isinstance(m, dict)]
    for row in rows:
        power = row.get("dpmsStatus")
        if row.get("name") != output or power not in (0, 1):
            continue
        locked = any("LOCK" in (m.get("solitaryBlockedBy") or []) for m in rows)
        address = row.get("solitary")
        covered = (isinstance(address, str)
                   and re.fullmatch(r"(?:0[xX])?[0-9a-fA-F]+", address) is not None
                   and int(address, 16) != 0)
        return not power or locked or covered
    return previous
PY
cat > /app/wallpaper.py <<'PY'
from policy import rate, sleeping


class Wallpaper:
    def __init__(self, output):
        self.output = output
        self.fps = self.serial = 0
        self.asleep = self.active = False
        self.job = None

    def tick(self, options, supplies, monitors):
        self.asleep = sleeping(self.output, monitors, self.asleep)
        was_active = self.active
        self.active = not (self.asleep or options.get("paused", False))
        fps = rate(options, supplies) if self.active else 0
        actions = []
        if fps != self.fps:
            self.fps = fps
            actions.append(("fps", fps))
        if self.active and not was_active:
            actions.extend(self.refresh())
        if not self.active and self.job is not None:
            actions.append(("cancel", self.job))
            self.job = None
        return actions

    def refresh(self):
        if not self.active or self.job is not None:
            return []
        self.serial += 1
        self.job = self.serial
        return [("poll", self.job)]

    def done(self, job):
        if job != self.job or self.job is None:
            return []
        self.job = None
        return [("paint", job)]
PY
