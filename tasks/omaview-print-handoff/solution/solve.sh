#!/bin/bash
set -eu
cd /app
cat >panel.py <<'PANEL'
"""Omaview Ctrl+P handler."""
from print_job import stage
from viewer import Station, View


def print_current(view: View, station: Station) -> None:
    # A Photo owns both the original bytes and the decoded raster. A path, or
    # the View that currently refers to it, has a shorter useful lifetime.
    photo, turns = view.photo, view.turns
    if photo is None:
        return
    title = photo.source.name

    def work():
        try:
            path = stage(photo, turns, station.spool)
        except (OSError, ValueError):
            station.notice(title, False)
            return

        def finished(accepted):
            path.unlink(missing_ok=True)
            station.notice(title, accepted)

        try:
            station.submit(path, title, finished)
        except OSError:
            finished(False)

    station.defer(work)
PANEL
cat >print_job.py <<'JOB'
"""Prepare a print input owned by exactly one request."""
from pathlib import Path
from tempfile import NamedTemporaryFile

from viewer import Photo, png


def displayed(rows, orientation, turns):
    # Transpose before reflecting for the four axis-swapping EXIF values.
    if orientation >= 5:
        rows = tuple(zip(*rows))
    if orientation in (2, 3, 6, 7):
        rows = tuple(row[::-1] for row in rows)
    if orientation in (3, 4, 7, 8):
        rows = rows[::-1]
    for _ in range(turns % 4):
        rows = tuple(zip(*rows[::-1]))
    return rows


def stage(photo: Photo, turns: int, spool: Path) -> Path:
    native = {"PNG": ".png", "JPEG": ".jpg", "TIFF": ".tif"}
    if photo.format in native and photo.orientation == 1 and turns % 4 == 0:
        data, suffix = photo.encoded, native[photo.format]
    else:
        data = png(displayed(photo.raster, photo.orientation, turns))
        suffix = ".png"

    # Even for passthrough the original can be overwritten before lp reads it.
    job = NamedTemporaryFile(dir=spool, suffix=suffix, delete=False)
    path = Path(job.name)
    try:
        with job:
            job.write(data)
    except OSError:
        path.unlink(missing_ok=True)
        raise
    return path
JOB
