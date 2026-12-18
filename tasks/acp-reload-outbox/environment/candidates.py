def candidates(db, host, now, limit):
    return db.execute("""
        SELECT a.agent, e.seq, a.workspace
        FROM agents a JOIN events e ON a.agent=e.agent
        WHERE a.host=? AND e.kind='error' AND e.message LIKE '%disconnected%'
          AND e.at >= ?
        ORDER BY e.at LIMIT ?
    """, (host, now-3600, limit)).fetchall()
