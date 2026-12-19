# Two terminals, four switches

My Omarchy activity plugin logged four switches when I focused two terminals.
Both had the same title. Zooming into the chart also moves time to the wrong
workspace. Repair `report(db, session, start, stop)` in /app/repair.py.
Use Python's standard library. The SQLite ledger is read-only.

Each row has a unique seq, a session, a microsecond timestamp us and a socket2
line. Replay just this session in (us, seq) order. The session is complete.
Addresses are opaque and can be reused after close. The input subset is:

* openwindow>>address,workspace,class,title registers a window.
* movewindow>>address,workspace and closewindow>>address update the registry.
  Unknown addresses are harmless. Workspace names can contain spaces.
* activewindow>>class,title starts a focus change. Titles can include commas.
  activewindow>>, clears focus when unpaired or paired with an empty v2.
  Other non-focus messages may be ignored.
* activewindowv2>>address supplies identity, or an empty address clears focus.

Pair a class event (including activewindow>>,) with the next focus message
only if that message is v2 within 2000 us inclusive. Non-focus traffic does
not interrupt a pair. Keep the first timestamp. Resolve the address against
the registry at that first instant, even if a move or close intervenes. A
known address wins over the text (including an empty activewindow>>,). An
unknown nonempty address keeps the text (if any) with workspace "?", while
an empty address always clears. A lone v2 uses its own instant.
For unpaired class events only, infer workspace from a unique exact class and
title match, otherwise use "?". Use "?" for a missing class.

Return chronological tuples (begin_us, end_us, class, workspace), one per
positive-length focused span clipped to [start, stop). A transition lasts
until the next transition, with its metadata frozen. Don't coalesce adjacent
switches, even to identical labels. Omit cleared time. No focus before the
first transition. A partner outside the report range still counts.
