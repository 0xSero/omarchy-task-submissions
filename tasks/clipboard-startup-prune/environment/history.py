"""The history owned by one shell process. Newest row comes first."""


def key(entry):
    if entry["type"] == "image":
        return "image", entry["path"]
    return "text", entry["text"]


class History:
    def __init__(self, store, limit):
        self.store = store
        self.limit = limit
        self.rows = []

    def loaded(self, rows):
        self.rows = rows

    def capture(self, entry):
        kept = [row for row in self.rows if key(row) != key(entry)]
        self._publish(([entry] + kept)[:self.limit])

    def clear(self):
        self._publish([])

    def _publish(self, rows):
        retired = [row for row in self.rows if row["type"] == "image" and row not in rows]
        self.rows = rows
        self.store.save(rows)
        if retired:
            self.store.defer(retired)
