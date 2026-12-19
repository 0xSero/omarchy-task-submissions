CREATE TABLE agents (
    host TEXT, agent TEXT, provider TEXT, archived INTEGER, workspace TEXT,
    PRIMARY KEY (host, agent)
);
CREATE TABLE events (
    host TEXT, agent TEXT, seq INTEGER, at INTEGER, kind TEXT, message TEXT,
    PRIMARY KEY (host, agent, seq)
);
CREATE TABLE outbox (
    host TEXT, agent TEXT, seq INTEGER, workspace TEXT, requested_at INTEGER,
    PRIMARY KEY (host, agent, seq)
);
