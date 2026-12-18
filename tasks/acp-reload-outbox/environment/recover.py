import json
import sqlite3
import sys

from candidates import candidates


def enqueue(path, host, now, limit):
    db = sqlite3.connect(path)
    result = []
    for agent, seq, workspace in candidates(db, host, now, limit):
        db.execute("INSERT OR IGNORE INTO outbox VALUES (?,?,?,?,?)",
                   (host, agent, seq, workspace, now))
        db.commit()
        result.append(agent)
    db.close()
    return result


if __name__ == "__main__":
    path, host, now, limit = sys.argv[1:]
    print(json.dumps(enqueue(path, host, int(now), int(limit))))
