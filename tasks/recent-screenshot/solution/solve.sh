#!/bin/bash
set -eu
cd /app
cat > capture.py <<'PY'
"""Called after a screenshot operation, including copy-only and failed saves."""
from recent import record


def finish(result, history):
    if result.remember and result.saved is not None:
        try:
            record(history, result.saved, result.when)
        except OSError:
            pass  # The writer has already committed the image.
    return result
PY

cat > recent.py <<'PY'
"""Maintain the screenshot's registration in the shared desktop bookmark file."""
from urllib.parse import quote_from_bytes
import xml.etree.ElementTree as ET

B = "{http://www.freedesktop.org/standards/desktop-bookmarks}"
M = "{http://www.freedesktop.org/standards/shared-mime-info}"
OWNER = "http://freedesktop.org"


def metadata(item):
    return item.find(f"info/metadata[@owner='{OWNER}']")


def new_item(href):
    item = ET.Element("bookmark", href=href)
    meta = ET.SubElement(ET.SubElement(item, "info"), "metadata", owner=OWNER)
    ET.SubElement(meta, M + "mime-type")
    ET.SubElement(meta, B + "applications")
    return item


def record(history, path, now):
    raw = history.read()
    try:
        root = ET.Element("xbel", version="1.0") if raw is None else ET.fromstring(raw)
    except (ET.ParseError, LookupError, ValueError):
        return
    if root.tag != "xbel" or root.get("version") != "1.0":
        return

    href = "file://" + quote_from_bytes(path, safe="!$&'()*+,/:=@")
    legacy = "file://" + quote_from_bytes(path, safe="")
    added = []
    uses = 1
    current = None
    # Snapshot the list before removing legacy records. A picker entry
    # may hold metadata from other applications, so update it in place.
    for item in root.findall("bookmark"):
        key = item.get("href")
        if key not in (href, legacy):
            continue
        added.append(item.attrib["added"])
        apps = metadata(item).find(B + "applications")
        for app in apps.findall(B + "application"):
            if app.get("name") == "Omasnap":
                uses += int(app.attrib["count"])
                apps.remove(app)
        if key == href:
            current = item
        else:
            root.remove(item)

    if current is None:
        current = new_item(href)
        root.append(current)
    current.attrib.update(added=min(added, default=now), visited=now, modified=now)
    meta = metadata(current)
    meta.find(M + "mime-type").set("type", "image/png")
    ET.SubElement(meta.find(B + "applications"), B + "application",
                  name="Omasnap", exec="'omaview %u'", count=str(uses), modified=now)
    history.replace(ET.tostring(root, encoding="utf-8", xml_declaration=True))
PY
