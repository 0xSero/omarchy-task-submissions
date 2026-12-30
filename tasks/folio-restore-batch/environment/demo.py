"""Run a single undo operation on a throwaway home volume."""
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote

from desk import Desk, Volume
from restore import restore_selected


def main():
    with TemporaryDirectory() as tmp:
        home = Path(tmp) / "home"
        vol = Volume(home, home / ".local/share/Trash")
        (vol.trash / "files").mkdir(parents=True)
        (vol.trash / "info").mkdir()
        live = home / "Trip"
        live.mkdir()
        (live / "notes.txt").write_text("today\n")
        vol.payload("Trip.1").mkdir()
        (vol.payload("Trip.1") / "map.txt").write_text("old map\n")
        vol.payload("f").write_text("old ticket\n")
        for slot, dest in [("f", live / "ticket.txt"), ("Trip.1", live)]:
            vol.note(slot).write_text(f"[Trash Info]\nPath={quote(str(dest))}\n")
        desk = Desk({"home": vol})
        picked = [("home", "f"), ("home", "Trip.1")]
        for key, result in restore_selected(desk, picked).items():
            print(key, result.relative_to(home) if result else "still trashed")
        print("Live files:")
        for f in sorted(home.glob("Trip*/*")):
            print(f"  {f.relative_to(home)}: {f.read_text().strip()}")


if __name__ == "__main__":
    main()
