Every time I configure a CMake project, Omarchy floods the desktop with
critical crash toasts. I mute the name from one toast, run configure
again, and the next crash toast still shows up.

Ordinary crashes still need those toasts, including crashes of binaries I
built or installed myself.

The crash watcher used here is copied to `/app/bin/omarchy-crash-watch`.
It reads journal JSON lines from the path given as its first argument and
prints one executable path per line for each crash that would raise a
toast. A capture from a configure is at
`/app/events/cmake-configure.jsonl`.

Fix `/app/bin/omarchy-crash-watch` so a CMake configure stops producing
that toast flood and ordinary crashes still print.
