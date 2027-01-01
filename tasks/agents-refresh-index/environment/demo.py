"""Run a short panel session with disposable, synthetic transcripts."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from archive import Archive
from panel import request


class Measured(Archive):
    def read(self, name, offset=0, size=-1):
        data = super().read(name, offset, size)
        self.bytes_read += len(data)
        return data


def reply(n):
    return json.dumps({
        "type": "assistant", "requestId": "r",
        "message": {"id": str(n), "usage": {"input_tokens": 9, "output_tokens": n}},
    }).encode() + b"\n"


def main():
    with TemporaryDirectory() as directory:
        root = Path(directory)
        state = root / "cache"
        state.mkdir()
        feed = Measured(root)
        limit = root / "remaining"
        limit.write_text("81")
        for n in range(1, 5):
            noise = b'{"type":"user","text":"' + b"x" * 131072 + b'"}\n'
            (root / f"{n}.jsonl").write_bytes(noise + reply(n))

        def run(now, action):
            feed.bytes_read = 0
            answer = request(action, feed, state, now)
            print(f"{now:2}s {action:7} {feed.bytes_read:7,} B  {answer}")

        run(0, "timer")
        limit.write_text("72")
        run(2, "refresh")
        with (root / "2.jsonl").open("ab") as out:
            out.write(reply(5))
        run(3, "timer")
        run(4, "refresh")
        run(5, "--force")


if __name__ == "__main__":
    main()
