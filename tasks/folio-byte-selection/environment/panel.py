"""The view model. Rows must survive a JSON round trip."""
import os

from fileops import native, object_key, uri


def read_folder(url: str) -> list[dict]:
    directory = native(url)
    rows = {}
    for name in sorted(os.listdir(directory)):
        path = os.path.join(directory, name)
        label = name.decode("utf-8", "replace")
        rows[label] = {
            "uri": uri(path),
            "label": label,
            "key": object_key(path),
            "folder": os.path.isdir(path),
        }
    return sorted(rows.values(), key=lambda row: row["label"].casefold())


def remap(before: list[dict], after: list[dict], selected: list[str]) -> list[str]:
    current = {row["uri"] for row in after}
    return [url for url in selected if url in current]
