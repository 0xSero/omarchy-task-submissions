Screen recording forgets where a clip was started. Fix the four bash scripts in
`/app/bin`: `omarchy-screenrecord-start`, `omarchy-screenrecord-stop`,
`omarchy-screenrecord-status` and `omarchy-screenrecord-lib.sh`. They are
called as `omarchy-screenrecord-start`, `omarchy-screenrecord-stop` and
`omarchy-screenrecord-status` with the stub tools in `PATH`.

The preferred recording folder is `OMARCHY_SCREENRECORD_DIR` when set,
otherwise `XDG_VIDEOS_DIR` as sourced from `~/.config/user-dirs.dirs`,
otherwise `$HOME/Videos`. A clip is named
`screenrecording-YYYY-MM-DD_HH-MM-SS.mp4` using the local clock. If that name
is already taken (a file, directory or symlink, even a dangling one), try
`-1`, `-2`, ... before `.mp4` until a free name is found, without changing
anything already on disk.

`start` launches `gpu-screen-recorder -o <path>` in the background and waits
for the recorder (a `gpu-screen-recorder` process) to create its own file. On success it prints nothing, does
not wait for the recorder to finish, and exits 0. If a recording is already
active, or the preferred folder is missing, or the recorder exits before
producing its file, `start` exits non-zero, prints nothing on stdout, leaves
no saved recording state behind, and removes only the partial file it created
itself. Another clip (even one with the same filename in a folder that has
since become preferred) must stay byte-for-byte untouched.

While a recording runs, the preferred folder may change, for example by
editing `~/.config/user-dirs.dirs`. `stop` must finish the clip that was
started, at the exact path it was started with (paths can contain spaces),
exactly once: it sends SIGINT, waits, and finalizes that file through
`finalize_recording`. On success it prints the finalized path on stdout and
exits 0. A second `stop`, or `stop` with no active recording, exits non-zero
and changes nothing. The next `start` must use the folder preferred at that
moment, never a folder pinned by an earlier recording.

`status` prints exactly `recording <saved path>` while the recorder started
by `start` is running, or exactly `idle` otherwise, and always exits 0. It must work when the
preferred folder is missing or has changed, and must never create a folder or
start a recording. A saved state whose recorder has already exited, even when
its pid now belongs to an unrelated process, counts as `idle`; `stop` must not
signal that unrelated process.
