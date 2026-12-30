"""A tiny file-operations backend. Only used with synthetic temporary volumes."""
from dataclasses import dataclass, field
from pathlib import Path


Key = tuple[str, str]


@dataclass(frozen=True)
class Volume:
    root: Path
    trash: Path

    def payload(self, slot: str) -> Path:
        return self.trash / "files" / slot

    def note(self, slot: str) -> Path:
        return self.trash / "info" / (slot + ".trashinfo")


@dataclass
class Desk:
    volumes: dict[str, Volume]
    busy: set[Key] = field(default_factory=set)
    calls: list[tuple[Key, Path]] = field(default_factory=list)

    def restore_one(self, key: Key, requested: Path) -> Path:
        """Move one entry, choosing a free name, and return the path actually used."""
        drive, slot = key
        volume = self.volumes[drive]
        self.calls.append((key, requested))
        if key in self.busy:
            raise OSError("Volume is busy")
        if not requested.is_relative_to(volume.root) or ".." in requested.parts:
            raise ValueError("Expected a destination on the original volume")
        if requested.is_relative_to(volume.trash) or requested == volume.root:
            raise ValueError("Expected a destination in the live tree")
        payload = volume.payload(slot)
        note = volume.note(slot)
        if not payload.exists() or not note.is_file():
            raise FileNotFoundError(slot)
        requested.parent.mkdir(parents=True, exist_ok=True)
        dest = requested
        suffix = "" if payload.is_dir() else requested.suffix
        stem = requested.name.removesuffix(suffix)
        n = 2
        while dest.exists():
            dest = requested.with_name(f"{stem} ({n}){suffix}")
            n += 1
        payload.rename(dest)
        note.unlink()
        return dest
