"""Cold-scan oracle, with an independent meter around each panel invocation."""

from collections import Counter
import json
import multiprocessing
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

APP = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/app")
sys.path.insert(0, str(APP))
from archive import Archive, replies, totals


def sample(root, action, now):
    from panel import request

    archive = Archive(root / "logs")
    calls = Counter()
    reads = Counter()

    class Meter:
        def remaining(self):
            calls["remaining"] += 1
            return archive.remaining()

        def files(self):
            calls["files"] += 1
            return dict(sorted(archive.files().items(), reverse=True))

        def read(self, name, offset=0, size=-1):
            calls["read"] += 1
            data = archive.read(name, offset, size)
            reads[name] += len(data)
            return data

    answer = request(action, Meter(), root / "state", now)
    return answer, calls, reads


PRIVATE = "This user text should stay in the transcript."
PADDING = json.dumps({"type": "user", "text": PRIVATE + "x" * 65536}).encode() + b"\n"


def event(message, inputs, outputs, request="job"):
    body = {"id": message, "usage": {"input_tokens": inputs, "output_tokens": outputs}}
    return json.dumps(
        {"type": "assistant", "message": body, "requestId": request},
        ensure_ascii=False,
    ).encode() + b"\n"


class Session:
    def __init__(self, root, workers):
        self.root = root
        self.workers = workers
        self.state = root / "state"
        self.state.mkdir()
        self.logs = root / "logs"
        self.logs.mkdir()
        self.feed = Archive(self.logs)
        self.limit = self.logs / "remaining"
        self.limit.write_text("93")
        self.previous = {}

    def put(self, name, data):
        path = self.logs / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
        return path

    def step(self, now, action="refresh", *, hit=False, appended=()):
        # No globals survive between jobs. The verifier alone owns the byte counts.
        run = self.workers.apply_async(sample, (self.root, action, now))
        answer, calls, reads = run.get(timeout=15)
        label = f"{action} at {now}s"

        if hit:
            assert not calls, f"{label} touched the feed during the reuse window"
            assert answer == self.last, f"{label} did not reuse the last result"
            return

        files = self.feed.files()
        rows = (row for name in sorted(files) for row in replies(self.feed.read(name)))
        expected = dict(totals(rows), remaining=self.feed.remaining())
        assert answer == expected, f"{label} returned {answer}, expected {expected}"
        assert calls.get("remaining"), f"{label} did not fetch the quota"
        for name, stamp in files.items():
            count = reads.get(name, 0)
            old = self.previous.get(name)
            detail = f"{label} read {count} bytes from {name}"
            if action == "--force":
                assert count >= stamp.size, detail + " during a full rebuild"
            elif stamp == old:
                assert count == 0, detail + " without any file change"
            elif name in appended:
                budget = stamp.size - old.size + 4096
                assert count <= budget, detail + f" for an append with budget {budget}"

        for path in self.state.rglob("*"):
            if path.is_file():
                assert PRIVATE.encode() not in path.read_bytes(), "Stored transcript text"
        self.previous, self.last = files, answer


def append(path, data):
    with path.open("ab") as stream:
        stream.write(data)


def clock(s):
    live = s.put("day one/run.jsonl", PADDING + event("job", 2, 7))
    s.put("day two/run.jsonl", PADDING + event("b", 4, 6))
    s.step(100, "timer")
    s.limit.write_text("37")
    s.step(101)
    s.limit.write_text("0")
    s.step(101)
    append(live, event("follow-up", 1, 6))
    s.step(120, "timer", hit=True)
    s.step(121, "timer", appended=["day one/run.jsonl"])
    s.limit.write_text("26")
    s.step(122, "timer", hit=True)
    s.step(112, "timer")
    s.step(113)


def fragments(s):
    row = event("山猫", 8, 12)
    split = row.index("山".encode()) + 1
    name = "工作 目录/main.jsonl"
    path = s.put(name, PADDING + event("a", 3, 7) + row[:split])
    s.step(1)
    append(path, row[split:-1])
    s.step(2, appended=[name])  # Valid JSON, still missing its newline.
    assert s.last["requests"] == 1
    s.step(3)
    append(path, b"\r\ninvalid\n\xff\n{}\n" + event("c", 9, 1))
    s.step(4, appended=[name])
    assert s.last["requests"] == 3
    append(path, event("c", 99, 10))
    s.step(25, "timer", appended=[name])
    s.step(26)


def copies(s):
    a = s.put("a/copy.jsonl", PADDING + event("x", 4, 10) + event("x", 1, 2))
    z = s.put("z/copy.jsonl", PADDING + event("x", 8, 10) + event("x", 5, 1, "other"))
    s.step(0, "timer")
    assert (s.last["input_tokens"], s.last["requests"]) == (13, 2)
    append(a, event("x", 6, 15))
    append(z, event("x", 7, 15) + event("y", 2, 5))
    s.step(1, appended=["a/copy.jsonl", "z/copy.jsonl"])
    z.unlink()
    s.step(2)
    assert (s.last["input_tokens"], s.last["output_tokens"]) == (6, 15)
    a.unlink()
    s.step(3)
    assert s.last["requests"] == 0
    path = s.put("new.jsonl", b"")
    s.step(4)
    append(path, event("fresh", 7, 1))
    s.step(5, appended=["new.jsonl"])


def rewrites(s):
    name = "history.jsonl"
    old = event("a", 1, 3) + PADDING + event("b", 3, 2)
    path = s.put(name, old)
    s.step(10)
    stamp = path.stat().st_mtime_ns
    temp = s.put("saved.tmp", event("c", 4, 4) + PADDING + event("b", 3, 2))
    os.utime(temp, ns=(stamp, stamp))
    temp.replace(path)
    s.step(11)  # New inode with the old size and timestamp.
    path.write_bytes(old)
    os.utime(path, ns=(stamp, stamp + 2_000_000_000))
    s.step(12)  # Same inode and size, different mtime.
    path.write_bytes(event("d", 5, 6) + PADDING + event("b", 3, 2) + event("e", 1, 7))
    s.step(13)  # Regrew in place, changed only the head of the old prefix.
    data = path.read_bytes().replace(event("e", 1, 7), event("e", 2, 1))
    path.write_bytes(data + event("f", 2, 8))
    s.step(14)  # Same head, changed end of the old prefix.
    path.write_bytes(event("g", 3, 4))
    s.step(15)
    s.step(16)


def repair(s):
    name = "restored.jsonl"
    path = s.put(name, PADDING + event("a", 4, 4))
    s.put("neighbor.jsonl", PADDING + event("a", 3, 1))
    s.step(0)
    stamp = path.stat().st_mtime_ns
    path.write_bytes(PADDING + event("a", 8, 7))
    os.utime(path, ns=(stamp, stamp))
    s.limit.write_text("14")
    s.step(1, "--force")
    s.step(2, "timer", hit=True)
    s.step(3)
    append(path, event("z", 9, 4))
    s.step(4, appended=[name])
    s.step(5, "--force")


if __name__ == "__main__":
    # Import the candidate only in single-use workers. On Linux a fork saves
    # interpreter startup time without sharing a previous request's globals.
    ctx = multiprocessing.get_context("fork" if sys.platform == "linux" else "spawn")
    with ctx.Pool(1, maxtasksperchild=1) as workers:
        for case in (clock, fragments, copies, rewrites, repair):
            with TemporaryDirectory() as directory:
                case(Session(Path(directory), workers))
            print(f"passed {case.__name__}", flush=True)
