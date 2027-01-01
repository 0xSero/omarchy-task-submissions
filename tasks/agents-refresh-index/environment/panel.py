"""The panel's timer, user refresh and the collector's repair command."""

import json

from usage import scan


def request(action, feed, state, now):
    if action == "timer":
        return collect(feed, state, now)
    if action in ("refresh", "--force"):
        return collect(feed, state, now, force=True)
    raise ValueError(action)


def collect(feed, state, now, *, force=False):
    summary = state / "answer.json"
    if not force and summary.exists():
        saved = json.loads(summary.read_text())
        if 0 <= now - saved["at"] < 20:
            return saved["answer"]

    answer = scan(feed, state / "index.json", force)
    answer["remaining"] = feed.remaining()
    summary.write_text(json.dumps({"at": now, "answer": answer}))
    return answer
