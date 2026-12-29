"""Try 'python demo.py'. All state, including the saved paths, is synthetic."""
from dataclasses import dataclass
import xml.etree.ElementTree as ET

from capture import finish


@dataclass(frozen=True)
class Result:
    requested: bytes | None  # proposed at capture time
    saved: bytes | None      # final path from the writer, None if no image persisted
    copied: bool             # also placed on clipboard
    remember: bool           # user's Recent preference
    when: str                # UTC, second resolution


class History:
    def __init__(self):
        self.data = None

    def read(self):
        return self.data

    def replace(self, data):
        self.data = data


def show(history):
    if history.data is None:
        print("  (empty)")
        return
    for item in ET.fromstring(history.data).findall("bookmark"):
        app = item.find(".//{*}application")
        print(f"  {item.get('href')}   {app.get('name')} x{app.get('count')}")


if __name__ == "__main__":
    path = b"/Pictures/R&D + 50%.png"
    store = History()
    for copy in (False, True):
        event = Result(path, path, copy, True, f"2026-12-19T13:05:0{int(copy)}Z")
        print("Save and copy" if copy else "Save")
        finish(event, store)
        show(store)
    print("Picker expects one file at file:///Pictures/R&D%20+%2050%25.png with two uses.")
