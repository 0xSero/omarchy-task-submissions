# The third monitor started a third scan

My Omarchy bar shows agent usage on the laptop and on two monitors. Login kicks off three copies of the updater. Unplugging and reconnecting HDMI starts another scan. When accounts approach their limit, I see frequent checks but the full activity report stops advancing. Sometimes a manual refresh gets lost too.

Fix `/app/panels.mjs` and `/app/requests.mjs`, the JavaScript core of this reduced bar. Run `node /app/demo.mjs` for a reproduction. No real providers are contacted. Use the supplied shell events and clock. Do not start processes or use real timers.

## Panel lifetime

Keep `mount(shell, output, render)` returning a handle with `request(kind, ids)` and `close()`. Each shell is an independent session. All its panels share the work and the latest snapshot. Replacing a panel on the same output retires its previous handle immediately. Requests and repeated closes on retired handles do nothing.

Show a newly mounted panel the cached snapshot once, if available. On completion, cache the new snapshot even if every panel has gone. Render it once to each still-current panel in mount order. A render callback may close or replace another panel or request a refresh. Deliver to the new panel just once. Finish the whole round of notifications before launching queued work.

## Clock and visibility

- Never start work while locked or without a live panel. Let an existing run finish. Keep its result, the pending work and the original deadlines. A lock inhibits starting work, not delivery of a completed snapshot.
- On a cold start, run a full update as soon as eligible. Thereafter a full scan is due 900 seconds after the most recent full completion, including a forced one.
- While `nearLimit` is true, also check limits every 180 seconds, measured from the last completed full scan or all-provider limits check. Checking only named providers moves neither deadline.
- At the next eligible instant handle overdue work once, even after a long absence. Recalculate on shell changes and completions. A long-running full scan satisfies full deadlines crossed during that scan. A limits check cannot do so. Keep at most one live alarm per session and none while locked, empty or collecting. A cancelled alarm already in the event queue can still fire once. Treat it as a wake-up, not a request.

## Requests

Start one collector at a time per shell. Accept explicit requests from current handles while unlocked. When busy, collapse them into **one** follow-up, even if the current run is of the same kind. Merge any work due at dispatch. From strongest to weakest, the argument lists are

1. `["omarchy-agent-usage-update", "--force"]` for `force`.
2. `["omarchy-agent-usage-update"]` for `normal`, a full update.
3. `["omarchy-agent-usage-update", "--limits-only"]` for `limits` with no IDs or an empty list, covering all providers.
4. The same limits command followed by sorted, distinct IDs for targeted `limits` requests. Union their IDs. Use ordinary JS string order and leave caller arrays alone.

An idle explicit request starts immediately. Neither a new panel nor an expired timer should create an extra follow-up when its work has already been satisfied. All time values are in seconds. See `/app/shell.mjs` for the event interface.
