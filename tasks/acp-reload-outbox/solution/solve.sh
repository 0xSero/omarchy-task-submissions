#!/bin/bash
set -eu
cat > /app/candidates.py <<'END_FILE'
def candidates(db, host, now, limit):
    return db.execute("""
        SELECT a.agent, e.seq, a.workspace
          FROM agents a JOIN events e ON (a.host,a.agent)=(e.host,e.agent)
         WHERE a.host=:host AND a.provider='hermes' AND a.archived=0
           AND e.seq=(SELECT MAX(x.seq) FROM events x
                      WHERE (x.host,x.agent)=(a.host,a.agent))
           AND e.kind='error' AND e.message LIKE 'ACP agent disconnected%'
           AND e.at BETWEEN :now-3600 AND :now
           AND NOT EXISTS (
               SELECT 1 FROM outbox q
                WHERE (q.host,q.agent)=(a.host,a.agent)
                  AND (q.seq=e.seq OR q.requested_at>:now-1800)
           )
         ORDER BY e.at, a.agent LIMIT :budget
    """, dict(host=host, now=now, budget=limit)).fetchall()
END_FILE
cat > /app/recover.py <<'END_FILE'
import json
import sqlite3
import sys
from contextlib import closing

from candidates import candidates


def enqueue(path, host, now, limit):
    with closing(sqlite3.connect(path, timeout=5)) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            batch = candidates(db, host, now, limit)
            db.executemany("INSERT INTO outbox VALUES (?,?,?,?,?)",
                           [(host, agent, seq, workspace, now)
                            for agent, seq, workspace in batch])
        return [agent for agent, _, _ in batch]


if __name__ == "__main__":
    path, host, now, limit = sys.argv[1:]
    print(json.dumps(enqueue(path, host, int(now), int(limit))))
END_FILE
