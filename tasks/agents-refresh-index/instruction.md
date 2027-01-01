# Refresh the Agents panel without rereading my history

Pressing `r` in Omarchy's Agents panel makes the disk busy even when I only want to see my remaining quota. After a long session, one more reply can trigger another large read. I still need the command-line repair option after restoring old logs from a backup.

Run `python /app/demo.py` for a small offline reproduction. Repair **only** `/app/panel.py` and `/app/usage.py` using the Python standard library. Keep the entry point `panel.request(action, feed, state, now)`. Each call may start in a fresh process. The supplied `state` directory starts empty and is the only persistent storage. Keep transcript bodies out of it.

## What a refresh means

* `timer` reuses the last answer while its age is in [0, 20) seconds. A hit leaves the original timestamp intact and makes no feed calls. At 20 seconds, or if the clock moved backwards, collect again.
* `refresh` always gets current totals and remaining quota, even twice in the same second.
* `--force` always rereads all transcripts from the start. It must repair stale data even if every file's metadata looks unchanged.

Every collection replaces the answer and updates the index. The next timer or manual refresh should benefit from that work.

## What counts

`feed.files()` maps relative names to `Stamp` values. `feed.read(name, offset=0, size=-1)` reads bytes at an absolute offset, with -1 meaning through EOF. `feed.remaining()` returns the current quota. Use only these methods to access the feed. Files stay still during each call.

Match a clean scan of the current files in sorted name order. Use the accounting rules in `archive.py` and include `remaining`. Only lines ending in LF count. A write can stop even halfway through a UTF-8 character. Several files can contain the same reply. Removing the winning copy should reveal the next best one.

## How much history to read

Outside `--force`, read zero transcript bytes for each unchanged file. For a genuine append, read at most the growth in bytes plus 4,096 bytes **per growing file**. The allowance covers boundary checks and an unfinished line of at most 1,024 bytes. Other files can be read in full.

The writer can replace a file while preserving size and modification time. It can also truncate and regrow a file in place between scans. For this exercise, any such growth that changes committed data changes the first or last 128 bytes of the old committed prefix (everything through the last LF, using the whole prefix if shorter). Ordinary corrections of the same size change the timestamp. A restore that preserves the entire stamp requires `--force`.

This is a reduced offline model of [Omarchy #26135](https://github.com/omacom/omarchy/issues/26135). The feed, accounting subset and byte budget are local to this exercise.
