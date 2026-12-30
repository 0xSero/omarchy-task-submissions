"""Transport between the Files view and the local filesystem."""
import os
from urllib.parse import quote, unquote_plus


def uri(path: bytes) -> str:
    return "file://" + quote(path.decode("utf-8", "replace"))


def native(url: str) -> bytes:
    return unquote_plus(url.removeprefix("file://")).encode("utf-8")


def object_key(path: bytes) -> str:
    info = os.stat(path)
    return f"{info.st_dev}:{info.st_ino}"


def rename(row: dict, new_name: str) -> str | None:
    folder = os.path.dirname(native(row["uri"]))
    old = os.path.join(folder, row["label"].encode("utf-8"))
    new = os.path.join(folder, new_name.encode("utf-8"))
    if not os.path.exists(old) or os.path.exists(new):
        return None
    os.rename(old, new)
    return uri(new)
