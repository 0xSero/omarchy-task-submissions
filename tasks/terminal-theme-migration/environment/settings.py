import json
import tomllib


def publish(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.new')
    tmp.write_bytes(data)
    tmp.replace(path)


def codex(path):
    text = path.read_text() if path.exists() else ''
    tomllib.loads(text)
    publish(path, (text + '\n[tui]\ntheme = "ansi"\n').encode())


def pi(path):
    if path.exists() and not path.stat().st_size:
        return
    doc = json.loads(path.read_bytes()) if path.exists() else {}
    doc['theme'] = 'omarchy-system'
    publish(path, json.dumps(doc).encode())
