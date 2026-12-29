# My displays trade places after I reconnect the dock

The two panels are the same model. When their ports switch, the wrong one
ends up on the left. Even when the final positions look right on paper,
Hyprland sometimes reports an overlap **during** the move. A fallback that
moves everything out of the way makes windows jump on each reconnect.

Fix `plan(monitors, identities, settings)` in `/app/layout.py` and its helper
`/app/positions.py`. These two files are the only files carried into the
verifier. Run `python /app/demo.py` to replay one reconnect. This is an offline
model of the position pass, after mode, rotation and scale have settled.

* The monitor list is a snapshot in arbitrary order. Ignore disabled outputs
  (`disabled` true) and mirrors (`mirrorOf` present and different from
  `"none"`). At most eight independent displays are active, initially
  disjoint. Their rectangles start at signed logical coordinates `x, y`.
  Divide the physical pixel width and height by the **live** scale, then swap
  those dimensions for odd `transform` values (0–7). Sizes divide evenly. Touching
  edges and corners are fine.
* `identities` maps each active connector name to its unique physical display
  key. This can be the connector itself as a fallback. Settings are
  tab-separated text in Omarchy's old or current format.
  Each nonempty line has mode, position, scale, optionally transform, and the
  identity last. Preserve empty fields. The last record for a display wins.
  A missing record or empty position means stay put. Positions look like
  `-1280x-90`. Other saved fields don't change the live geometry in this pass.
* Return a list of `(connector, x, y)` moves, or `None` if the requested final
  rectangles would overlap, including with an unmoved display. Each command
  takes effect immediately. No intermediate overlap is allowed. Never move
  a display that's already in place. Temporary moves to vacant integer
  coordinates are allowed. Use the **fewest commands** possible to minimize
  disruptive window jumps. Any equally short legal sequence is fine.
* Don't modify the inputs. A second run after a successful restore should
  return an empty list.
