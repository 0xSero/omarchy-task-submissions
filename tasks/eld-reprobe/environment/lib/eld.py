"""Read ALSA ELD procfs snapshots for the Omarchy audio picker."""
import json


def load_snapshot(snapshot_dir):
    meta = json.loads((snapshot_dir / "meta.json").read_text(encoding="utf-8"))
    cards_dir = snapshot_dir / "cards"
    cards = []
    if cards_dir.is_dir():
        for slot in sorted(cards_dir.iterdir()):
            meta_file = slot / "card.json"
            if not meta_file.is_file():
                continue
            card = json.loads(meta_file.read_text(encoding="utf-8"))
            eld_dir = slot / "eld"
            eld_files = {}
            if eld_dir.is_dir():
                for entry in sorted(eld_dir.iterdir()):
                    if entry.is_file():
                        eld_files[entry.name] = entry.read_text(encoding="utf-8")
            card["eld"] = eld_files
            cards.append(card)
    return meta, cards


def parse_card_labels(card):
    labels = {}
    for i, filename in enumerate(sorted(card["eld"])):
        for line in card["eld"][filename].splitlines():
            if line.startswith("monitor_name"):
                labels[f'{card["id"]}:HDMI{i}'] = line.split()[-1]
    return labels
