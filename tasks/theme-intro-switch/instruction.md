# Theme intro switcher stalls on same-named wallpapers

An Omarchy theme change can replace `current/theme` while leaving the
background link text as `current/theme/backgrounds/1-horizon.webp`. If the
old theme and the new theme both contain that filename, the outgoing intro
must still be cancelled immediately. The new theme must start its own intro
and reveal its palette without waiting for the old clip.

Repair `/app/assets.py` and `/app/intro.py`. Do not add dependencies or
use the network.

The verifier creates two real theme directories with the same wallpaper and
intro basenames and repoints a mutable `current/theme` symlink. It exercises
rapid A→B→A changes, late callbacks from cancelled clips, duplicate requests,
missing clips, and a non-animated still. A correct repair treats the resolved
theme asset as the identity, cancels an active token before starting the next
one, and ignores callbacks belonging to an older generation. It must reveal
each current request exactly once and leave a still without a clip usable.

Keep the existing public functions, `IntroCoordinator` methods, `playing`
flag and event list. Emit `start:<resolved path>` on a new request,
`cancel:<token>` for an interrupted intro and `reveal:<resolved path>` on
completion. Return a distinct string token per request. A duplicate of the
current or already revealed asset returns its token without new events.
An explicit `cancel(token)` ends playback without revealing and permits a
fresh request for that asset. Both `finish` and `cancel` return true only
when they end the currently playing token. A new request without a clip or
with `animate=False` reveals synchronously after cancelling any active intro.

Run `python /app/demo.py` to see the original stall. The public report is
[Omarchy issue #25746](https://github.com/omacom/omarchy/issues/25746).

