# Two reloads for one disconnected chat

After an Omarchy suspend, the Paseo recovery timer sometimes reloads a chat
that has already reconnected. Running the helper manually during the timer
can also enqueue duplicates or lose a whole batch. Fix /app/recover.py and
/app/candidates.py. This is an offline copy of the dispatcher. Never launch
agents or contact a daemon. See schema.sql. Try python demo.py.

Keep the CLI python recover.py DATABASE HOST NOW LIMIT (integer seconds and
positive limit). It queues reloads by inserting outbox rows and prints a JSON
list of agent IDs it actually queued, in order. A row contains host, agent,
the triggering seq, workspace from the registry and requested_at=NOW.
Only insert into outbox. Leave all other data and the schema intact.

For each non-archived hermes agent on HOST, consider its newest event by
sequence number, regardless of its timestamp. Only an error whose message
starts with "ACP agent disconnected" (case insensitive) can qualify. Event
time must be in [NOW-3600,NOW]. An event with a higher seq supersedes earlier
ones even if that newer event cannot qualify. A different host with the same
agent ID is independent.

Skip an already queued seq forever. Also skip agents with any reload request
less than 1800 seconds ago, including future requests after clock rollback.
Exactly 1800 seconds is eligible. Order by event time oldest first, then
agent ID (SQLite binary order). Apply LIMIT after all filtering.

Commit the whole batch atomically. If a write fails, exit nonzero without
leaving any of that batch in the queue. Concurrent successful invocations
must behave like consecutive runs, including filling remaining slots when
another invocation wins the race. Allow ordinary SQLite lock waits of up
to five seconds. Use parameter binding for arbitrary host and ID strings.
