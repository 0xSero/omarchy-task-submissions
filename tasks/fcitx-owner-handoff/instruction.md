# The keyboard badge survives an Fcitx restart

I restarted Fcitx5 with a different profile. Even after the new owner was up,
Omarchy still showed US. A second restart sometimes fixed it. With a service
override removed, it could also read the login shell's private profile.

Run `cd /app && node demo.mjs`. In this replay only the new owner's
`keyboard-jp` should reach the badge. Fix `/app/bin/profile-path` and
`/app/shell/OwnerLane.js`. Keep the host API and the supplied parser.

## Which profile belongs to this owner?

`bash bin/profile-path owner` gets a readable snapshot of the bus owner's
environment on stdin (NUL-terminated `KEY=value` entries, possibly none).
Use only its overrides. If HOME is absent or empty, use the login HOME.
With `session` instead of `owner`, the snapshot was unavailable. Ignore
stdin and use the process environment.

Print one path and a newline. A nonempty FCITX_CONFIG_HOME is the profile
directory. Otherwise use `XDG_CONFIG_HOME/fcitx5` or, for missing or empty
XDG_CONFIG_HOME, `HOME/.config/fcitx5`. Anchor relative directories at
the selected HOME and append `/profile`. Values are literal, including
spaces, backslashes and equals signs. Homes are absolute. The snapshots
have unique keys, no newlines, trailing slashes, dot segments or symlinks.

## Which result is still current?

The shell loads the file as a classic script with `Profile` in scope.
`createIndicator(io)` starts idle. The host calls:

- `refresh()` at startup and whenever the bus owner might have changed.
  Immediately invalidate all earlier work, even if the path will be the
  same. Start `io.resolve(done)`. If a lookup is busy, discard its result
  and make exactly one follow-up lookup for that burst when it finishes.
- A current lookup supplies a path or null. On null call
  `io.show(null, null)` once and stop watching the old file. On a path,
  watch it and request a fresh `io.read(path, done)`, even for a restart
  at the same path.
- `changed(file)` requests a fresh read only for the current resolved file.
  Ignore notices while resolving. A newer request invalidates an older
  read immediately. Combine waiting reads into one for the latest file.
- Only a current read may call `io.show(path, Profile.singleKeyboard(text))`,
  exactly once, including for a failed read (null text). A null method
  delegates to the live watcher. Keep accepting file notices for this path.
- `close()` permanently stops all work and output, including late callbacks.

The host has one lookup slot and one read slot. They can run together.
An occupied slot can't be cancelled or reused until its callback fires.
Callbacks fire once, possibly inline. Start pending work as soon as its
own slot is free. No timers, polling or background processes are available.
