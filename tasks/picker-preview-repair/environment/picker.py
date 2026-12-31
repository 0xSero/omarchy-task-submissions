"""Reduced Omarchy image menu for the theme picker's PNG preview directory."""
import argparse
import os
import subprocess

from catalog import Catalog


def choose(catalog, lazy):
    rows = catalog.read()
    if rows is not None:
        return rows

    visible = []
    for image, thumb in catalog.build():
        if not os.path.isfile(thumb):
            if lazy:
                visible.append((image, image))
                continue
            subprocess.run(["bash", "/app/thumbnail.sh", image, thumb])
        if os.path.isfile(thumb):
            visible.append((image, thumb))
    if not lazy:
        catalog.publish(visible)
    return visible


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--print-rows", action="store_true", required=True)
    parser.add_argument("--lazy-thumbnails", action="store_true")
    parser.add_argument("directory")
    args = parser.parse_args()
    for row in choose(Catalog(args.directory), args.lazy_thumbnails):
        print(*row, sep="\t")
