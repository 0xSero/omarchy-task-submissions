#!/bin/bash
set -eu
cd /app
python - <<'PY'
import xml.etree.ElementTree as ET

p = "50-omarchy.conf"
root = ET.parse(p).getroot()
defaults = root.find("match")
defaults.remove(defaults.find("edit[@name='locale_hint']"))
families = [m for m in root.findall("match[test]") if m.find("test").get("name") == "family"]
root[:] = [defaults]

# A langset compares components, so "kok" is not "ko". A parent can
# match its children too: zh-Hant matches both zh-Hant-HK and zh-Hant-TW.
# Resolve such ties with the conventional parent choice last. Plain zh
# matches every Chinese test, so zh-CN must finish the Chinese group.
regions = [
    ("zh", "SC"), ("zh-HK", "HK"), ("zh-MO", "HK"), ("zh-Hant-HK", "HK"),
    ("zh-TW", "TC"), ("zh-Hant-TW", "TC"), ("zh-CN", "SC"),
    ("yue", "HK"), ("ko", "KR"), ("ja", "JP"),
]

# Let a recognized first value override any regional session preference.
for scope in ("any", "first"):
    for tag, region in regions:
        rule = ET.SubElement(root, "match", target="pattern")
        test = ET.SubElement(rule, "test", name="lang", qual=scope, compare="contains")
        ET.SubElement(ET.SubElement(test, "langset"), "string").text = tag
        edit = ET.SubElement(rule, "edit", name="omarchy_region", mode="assign_replace")
        ET.SubElement(edit, "string").text = region

for rule in families:
    rule.find("edit").set("binding", "strong")
    root.append(rule)

ET.indent(root)
ET.ElementTree(root).write(p, encoding="utf-8", xml_declaration=True)
PY
