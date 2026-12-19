Since today's Omarchy update, Super+Shift+T opens btop as well as Typora, and
Hyprland shows an error banner about my touchpad gestures. I had already moved
btop off its old key and set up my own 3-finger swipes before the update.

Fix it in my config under `/home/demo/.config/hypr`. The Omarchy defaults in
`/usr/share/omarchy` are replaced on every update, so don't edit them.
`hypr-sim` replays the config offline (`hypr-sim`, `hypr-sim press "SUPER +
SHIFT + T"`, `hypr-sim swipe 3 up`).

- Every key of mine should do only what I set it to. Omarchy's Alt+Tab and
  Alt+Shift+Tab are meant to do two things at once, and Super+drag must still
  move windows while Super+double-click pops them out.
- My 3-finger swipe up (fullscreen) and down (close) must work with no config
  errors. Keep the rest of Omarchy's default bindings and gestures.
