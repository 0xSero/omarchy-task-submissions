#!/bin/sh
set -eu
cat > "$APP_ROOT/assets.py" <<'PY'
from pathlib import Path
import os

def inspect_background(link):
    link = Path(link)
    resolved = link.resolve(strict=True)
    clip = resolved.parent / "intros" / (resolved.stem + ".mp4")
    return {"link": str(link), "raw_target": os.readlink(link),
            "resolved": str(resolved), "name": resolved.name,
            "clip": str(clip) if clip.is_file() else None}

def asset_identity(info):
    return info["resolved"]
PY
cat > "$APP_ROOT/intro.py" <<'PY'
from assets import asset_identity

class IntroCoordinator:
    def __init__(self):
        self.active = None
        self.playing = False
        self.events = []
        self._serial = 0

    def switch(self, info, animate=True):
        identity = asset_identity(info)
        if self.active and identity == self.active["identity"]:
            if self.playing:
                self.events.append("queued-same:" + identity)
            return self.active["token"]
        if self.playing:
            self.events.append("cancel:" + self.active["token"])
            self.playing = False
        self._serial += 1
        token = f"{self._serial}:{identity}"
        self.active = {"token": token, "identity": identity}
        self.events.append("start:" + identity)
        if animate and info.get("clip"):
            self.playing = True
        else:
            self.events.append("reveal:" + identity)
        return token

    def finish(self, token):
        if self.active and token == self.active["token"] and self.playing:
            self.playing = False
            self.events.append("reveal:" + self.active["identity"])
            return True
        return False

    def cancel(self, token):
        if self.active and token == self.active["token"] and self.playing:
            self.playing = False
            self.events.append("cancel:" + token)
            return True
        return False
PY

