import json
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

host = "demo's desk"
message = "ACP agent disconnected (signal TERM)"
T = 10000


def cmd(limit, target=host, now=T):
    return [sys.executable, "/app/recover.py", str(path), target, str(now), str(limit)]


def run(limit, target=host, now=T):
    return json.loads(subprocess.check_output(cmd(limit, target, now), timeout=8))


def add(key, at=T-10, provider="hermes", archived=0, text=message, target=host):
    db.execute("INSERT INTO agents VALUES (?,?,?,?,?)",
               (target,key,provider,archived,"/work/Two Words/" + key))
    event(key, 7, at, "error", text, target)


def event(key, seq, at, kind, text, target=host):
    db.execute("INSERT INTO events VALUES (?,?,?,?,?,?)",(target,key,seq,at,kind,text))


def item(key, seq=7, at=T, target=host):
    return (target,key,seq,"/work/Two Words/"+key,at)


def rows(table):
    return sorted(db.execute("SELECT * FROM " + table).fetchall())


def protected():
    return [rows(t) for t in ("sqlite_master","agents","events","notes")]


def setup():
    connection = sqlite3.connect(path)
    connection.executescript(Path("/app/schema.sql").read_text())
    connection.execute("CREATE TABLE notes (body TEXT)")
    connection.execute("INSERT INTO notes VALUES ('retain me')")
    return connection


with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "User data.sqlite"
    db = setup()
    add("stale",T-3601)
    add("future",T+1)
    add("retired",archived=1)
    add("other",provider="other")
    add("suffix",text="Not an " + message)
    add("closed")
    event("closed",8,T-30,"ready","back")
    add("different")
    event("different",11,T,"error","Disk full")
    add("waiting")
    event("waiting",9,T-3601,"error",message)
    add("later")
    event("later",8,T+4,"error",message)
    add("other-host",target="tower")
    add("same",target="tower")
    add("same",T-3600,text=message.swapcase())
    add("B",T-20)
    add("A's",T-20)
    add("active",T)
    event("active",20,T,"error",message)
    add("cool",T-300)
    add("rollback",T-300)
    add("queued",T-300)
    old = [item("B",2,T-1800),item("cool",6,T-1799),
           item("rollback",4,T+12),item("queued",7,T-4000),item("same",7,T,"tower")]
    db.executemany("INSERT INTO outbox VALUES (?,?,?,?,?)",old)
    db.commit()
    keep = protected()
    assert run(2) == ["same","A's"]
    assert run(3) == ["B","active"]
    assert run(8) == []
    assert run(5,"tower") == ["other-host"]
    assert run(1,now=T+1) == ["cool"]
    assert rows("outbox") == sorted(old+[item("same"),item("A's"),item("B"),
        item("active",20),item("other-host",target="tower"),item("cool",at=T+1)])
    assert protected() == keep
    db.close()

    path = Path(folder) / "failure.sqlite"
    db = setup()
    for key in "abcdef":
        add(key)
    db.execute("""CREATE TRIGGER reject_b BEFORE INSERT ON outbox WHEN NEW.agent='b'
                  BEGIN SELECT RAISE(ABORT,'device unavailable'); END""")
    db.commit()
    keep = protected()
    assert subprocess.run(cmd(3),capture_output=True,timeout=8).returncode != 0
    assert rows("outbox") == [] and protected() == keep
    db.execute("DROP TRIGGER reject_b")
    db.commit()
    keep = protected()
    jobs = [subprocess.Popen(cmd(2), stdout=subprocess.PIPE) for _ in range(3)]
    batches = []
    for job in jobs:
        output, _ = job.communicate(timeout=8)
        assert job.returncode == 0
        batches.append(json.loads(output))
    assert sorted(batches) == [["a","b"],["c","d"],["e","f"]]
    assert rows("outbox") == [item(k) for k in "abcdef"]
    assert protected() == keep
    db.close()
