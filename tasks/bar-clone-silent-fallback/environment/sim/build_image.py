"""Image build step: fill in the stock shell folders and the package cache.

Run once by the Dockerfile, then deleted.

* Ui/ and Commons/ get a small placeholder for every type their qmldir lists
  that is not shipped as a real file (only the names matter offline).
* The Omarchy 4.0.6 package (the shell files this task needs) is packed into
  /var/cache/pacman/pkg like pacman leaves it after an upgrade.
"""

import sys
import tarfile
from pathlib import Path

shell = Path(sys.argv[1])
pkg_src = Path(sys.argv[2])
pkg_out = Path(sys.argv[3])

for folder in ("Ui", "Commons"):
    qmldir = shell / folder / "qmldir"
    for raw in qmldir.read_text().splitlines():
        parts = raw.split()
        if not parts or parts[0] == "module":
            continue
        singleton = parts[0] == "singleton"
        if singleton:
            parts = parts[1:]
        target = shell / folder / parts[2]
        if target.exists():
            continue
        head = "pragma Singleton\n\n" if singleton else ""
        base = "QtObject" if singleton or parts[0] in ("PanelController",) else "Item"
        target.write_text(f"{head}import QtQuick\n\n// {parts[0]} (Omarchy 4.6.1; body omitted from the offline image)\n{base} {{\n}}\n")

pkg_out.parent.mkdir(parents=True, exist_ok=True)
with tarfile.open(pkg_out, "w:xz") as tar:
    info = tarfile.TarInfo(".PKGINFO")
    data = b"pkgname = omarchy\npkgver = 4.0.6-1\narch = x86_64\n"
    info.size = len(data)
    import io
    tar.addfile(info, io.BytesIO(data))
    for path in sorted(pkg_src.rglob("*")):
        tar.add(path, arcname=str(path.relative_to(pkg_src)), recursive=False)
