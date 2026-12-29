"""The local screenshot hook writes to the desktop's shared Recent file."""
from urllib.parse import quote_from_bytes
import xml.etree.ElementTree as ET

B = "{http://www.freedesktop.org/standards/desktop-bookmarks}"
M = "{http://www.freedesktop.org/standards/shared-mime-info}"
OWNER = "http://freedesktop.org"


def record(history, path, now):
    href = "file://" + quote_from_bytes(path, safe="")
    raw = history.read()
    try:
        root = ET.fromstring(raw) if raw else ET.Element("xbel", version="1.0")
    except ET.ParseError:
        root = ET.Element("xbel", version="1.0")

    # A screenshot may replace a previous one at the same location.
    for old in root.findall("bookmark"):
        if old.get("href") == href:
            root.remove(old)
    item = ET.SubElement(root, "bookmark", href=href, added=now, visited=now, modified=now)
    meta = ET.SubElement(ET.SubElement(item, "info"), "metadata", owner=OWNER)
    ET.SubElement(meta, M + "mime-type", type="image/png")
    apps = ET.SubElement(meta, B + "applications")
    ET.SubElement(apps, B + "application", name="Omasnap", count="1",
                  modified=now, exec="'omaview %u'")
    history.replace(ET.tostring(root, encoding="utf-8", xml_declaration=True))
