"""Omaview Ctrl+P handler."""
from print_job import prepared
from viewer import Station, View


def print_current(view: View, station: Station) -> None:
    if view.photo is None:
        return

    def work():
        photo = view.photo
        title = photo.source.name
        try:
            with prepared(photo, view.turns, station.spool) as path:
                station.submit(path, title, lambda ok: station.notice(title, ok))
        except OSError:
            station.notice(title, False)

    station.defer(work)
