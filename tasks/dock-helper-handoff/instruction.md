A pinned editor is already open. Click its icon and the dock starts a second
copy. Removing the editor's deep-link handler seems to fix it until the next
update. Some users pinned the helper's desktop ID years ago. Their pin must
bring the editor forward too.

Repair this headless Omarchy dock in `/app/registry.js` and `/app/dock.js`.
Keep the CommonJS entry point `render(frame)` in `dock.js`. Only those two
files transfer to the verifier. Run `node /app/replay.js` to replay three
successive snapshots of the same session. In each one the sole tile should
be pinned as `quill`, contain window `0x7` and focus it on click.

Each frame is a full snapshot. The shell can replace a desktop file, edit a
pin or move a window between calls. It may update the same objects and arrays
in place, with no length change. Use their current contents for every render.
Leave the input and saved pins intact.

### Which launcher owns a window?

`entries` is the current catalog with unique desktop IDs (suffix already
removed). An entry with `noDisplay: true` still handles links, but must
never supply a launcher. Match nonempty IDs exactly, including case.

* A visible desktop ID equal to the Wayland `appId` wins.
* Otherwise use a visible entry whose `startupWMClass` equals the app ID.
  For multiple visible claimants, use one only if exactly one of them is
  pinned by its own desktop ID. Never guess from catalog order or display name.
* Use the same rule to recover old pins. Trim each saved pin and strip one
  optional `.desktop` suffix first. Only direct pins count in a tie. Skip
  unresolved pins and collapse aliases at the first occurrence.

### Tiles and clicks

Return an array of `{key, pinned, windows, action}` as in the current code.
Keep pins first in saved order, including idle ones. Then add unpinned tiles
in first-window order. Group windows once, under the resolved desktop ID.
`windows` is the ordered list of their addresses in snapshot order.

Keep the existing workspace and click behavior. A regular window needs a
launcher and a positive workspace ID. The only special workspace shown is
`special:minimized`. Its windows must remain restorable even without a
launcher, in which case use their raw app ID as a temporary unpinned key.
Ignore windows with an empty app ID.

A click produces one action, `["launch", desktopId]`, `["focus", address]`
or `["restore", address]`. In `cycle` mode consider every window. In
`workspace` mode consider local and minimized windows. In `new` mode
consider only minimized ones. Prefer the current workspace, then minimized,
then other workspaces, with stable ties. If a candidate is active, advance
one in this order with wraparound. Launch only when there is no candidate.
