#!/bin/bash
set -eu
python - <<'PY'
from pathlib import Path

path = Path("/app/headset.py")
prefix = path.read_text().split("    def drop(")[0]
path.write_text(prefix + '''    def drop(self, role):
        node = self.nodes.pop(role, None)
        if node is None:
            return
        node.stop()
        if not self.nodes:
            self.transport.release()
            self.graph.select("a2dp")

    def restore_music(self):
        for role in list(self.nodes):
            self.drop(role)
''')

path = Path("/app/transport.py")
src = path.read_text()
for signature in ("ready(self, handle, ok)", "lost(self, handle)"):
    header = f"    def {signature}:\n"
    src = src.replace(header, header + "        if handle != self.handle:\n            return\n")
path.write_text(src)
PY
