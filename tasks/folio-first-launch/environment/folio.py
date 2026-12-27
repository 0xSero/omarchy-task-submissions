"""The package, open windows, import preview and first-launch handoff."""

import json


class Folio:
    def __init__(self, installed="json", windows=()):
        self.installed = installed  # None, "gtk" or "json"
        self.windows = tuple(windows)  # one "gtk" or "json" per open window

    def preview(self, stage):
        """The UI reads a fully written staging file before publication."""
        print("Preview", json.loads(stage.read_bytes()))

    def publish(self, stage, output, install):
        """First launch can claim output just before this call to install."""
        install(stage, output)


if __name__ == "__main__":
    import os
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from migrate import migrate

    with TemporaryDirectory() as root:
        os.environ["XDG_CONFIG_HOME"] = root
        gtk = Path(root) / "gtk-3.0" / "bookmarks"
        gtk.parent.mkdir()
        gtk.write_text("file:///Work%20notes/ My work\nfile:///Work%20notes Copy\n")
        print("Old window still open", migrate(Folio("json", ["gtk"])))
        gtk.write_text("file:///Sketches New pin\n")
        print("Window closed", migrate(Folio()))
        print((Path(root) / "folio" / "bookmarks.json").read_text())
