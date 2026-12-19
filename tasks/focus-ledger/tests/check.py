"""Build known spans, encode as noisy socket2 sessions, then crop independently."""
import random
import sqlite3
import sys

sys.path.insert(0, "/app")
from repair import report


def exercise(name, rows, expected, end):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE events(seq INTEGER PRIMARY KEY, session TEXT, us INTEGER, line TEXT)")
    records = []
    for i, (us, line) in enumerate(rows):
        records.append((2*i, name, us, line))
        records.append((2*i+1, "other", us, "activewindow>>wrong,session"))
    db.executemany("INSERT INTO events VALUES (?,?,?,?)", reversed(records))
    db.commit()
    db.execute("PRAGMA query_only=ON")
    cuts = {0, end, *(t for t, _ in rows)}
    for lo, hi in [(0, end), (end, end), (end, end+9)] + [
        window for t in sorted(cuts) for window in
        [(0, t), (t, end), (max(0, t-1), t+1)]
    ]:
        # Last span continues through queries past the fixture boundary.
        want = [(max(lo, a), min(hi, b), app, desk)
                for a, b, app, desk in expected if max(lo, a) < min(hi, b)]
        got = report(db, name, lo, hi)
        assert got == want, (name, lo, hi, want, got)
    assert db.execute("SELECT * FROM events ORDER BY seq").fetchall() == records
    db.close()


INF = 10**12
exercise("empty", [], [], 50)
exercise("edge", [
    (1, "openwindow>>a,dev area,foot,a,b"),
    (2, "activewindow>>foot,a,b"),
    (3, "activewindow>>foot,a,b"),
    (4, "movewindow>>a,2"),
    (5, "closewindow>>a"),
    (6, "openwindow>>a,3,code,new"),
    (2003, "activewindowv2>>a"),
    (2004, "activewindow>>code,new"),
    (4005, "activewindowv2>>unseen"),
    (4006, "activewindow>>,"),
    (4007, "activewindowv2>>a"),
    (4008, "activewindow>>foo,bar"),
    (4009, "activewindowv2>>"),
    (4010, "activewindowv2>>a"),
    (4010, "activewindow>>music,radio"),
    (4011, "activewindowv2>>gone"),
    (4012, "activewindowv2>>"),
    (4013, "activewindow>>code,new"),
    (4014, "movewindow>>a,4"),
    (4015, "activewindowv2>>a"),
    (4016, "closewindow>>a"),
    (4017, "activewindowv2>>a"),
    (4018, "activewindow>>,"),
    (4020, "activewindow>>foot,final"),
], [
    (2, 3, "foot", "dev area"), (3, 2004, "foot", "dev area"),
    (2004, 4005, "code", "3"), (4005, 4006, "?", "?"),
    (4006, 4008, "code", "3"), (4010, 4012, "music", "?"),
    (4013, 4017, "code", "3"), (4017, 4018, "?", "?"),
    (4020, INF, "foot", "?"),
], 5000)

for seed in range(12):
    rng = random.Random(seed)
    app = f"term-{seed}"
    desks = [f"desk {i}" for i in rng.sample(range(100), 3)]
    rows = [(0, f"openwindow>>{i},{ws},{app},same,title") for i, ws in enumerate(desks)]
    rows.append((1, f"activewindow>>{app},same,title"))
    spans = [(1, 10, app, "?")]
    for i in range(8):
        t = 10 + i*10
        addr = rng.randrange(3)
        rows.extend([(t, f"activewindow>>{app},same,title"),
                     (t+1, "workspace>>ignored"),
                     (t+2, f"activewindowv2>>{addr}")])
        spans.append((t, t+10, app, desks[addr]))
    rows.append((90, "activewindow>>,"))
    exercise(f"rapid-{seed}", rows, spans, 100)

# An imported batch can have later sequence numbers but earlier timestamps.
# A v2 followed by a class event is two changes, never a reversed pair.
exercise("import", [
    (12, "activewindowv2>>z"),
    (13, "activewindow>>editor,draft,1"),
    (1, "openwindow>>z,7,term,project"),
    (2, "openwindow>>y,notes,editor,draft,1"),
    (14, "movewindow>>y,archive"),
    (22, "activewindow>>editor,draft,1"),
    (23, "activewindowv2>>y"),
    (25, "activewindowv2>>z"),
    (25, "activewindowv2>>y"),
    (26, "activewindow>>editor,draft,1"),
    (27, "activewindowv2>>mystery"),
    (28, "activewindowv2>>"),
], [(12, 13, "term", "7"), (13, 22, "editor", "notes"),
    (22, 25, "editor", "archive"), (25, 26, "editor", "archive"),
    (26, 28, "editor", "?")], 40)

# Two windows share a class but only one matches the complete title.
# A known v2 address supersedes stale text, even on the same timestamp.
exercise("standup's notes", [
    (0, "openwindow>>x,work,term,logs,one"),
    (1, "openwindow>>y,play,term,logs,two"),
    (2, "activewindow>>term,logs,two"),
    (3, "activewindow>>stale,elsewhere"),
    (3, "activewindowv2>>x"),
    (4, "activewindow>>,"),
    (5, "activewindow>>,untitled"),
    (6, "activewindowv2>>missing"),
    (7, "activewindowv2>>"),
], [(2, 3, "term", "play"), (3, 4, "term", "work"),
    (5, 7, "?", "?")], 10)
