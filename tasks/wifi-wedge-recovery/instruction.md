On wake NetworkManager still says connected, but the station has no link. My Omarchy recovery watcher sometimes resets a working hotspot instead. A blocked USB adapter can also suppress recovery of a different radio. Repair /app/evidence.py and /app/watcher.py. Run python /app/replay.py for a trace. This is offline: use the supplied snapshots and callbacks, never real network commands.

Keep Watcher(reload, notify).poll(now, radio, status, devices). Each poll is a full snapshot at increasing monotonic seconds, possibly starting at zero. devices maps interface names to immutable Device records (see snapshot.py). A phy identifies one physical radio, even through interface renames. status is the captured terse DEVICE:TYPE:STATE text with unique plain names, or None on timeout. Only wifi rows count. radio is enabled, disabled, error or timeout.

### When is recovery justified?

- Disabled or error: do nothing. If the global radio or status query timed out, only an interface whose own info query timed out provides evidence. Never infer a missing adapter from a failed listing.
- With both global queries successful: a wifi interface reported connected (including connected followed by a space and details), or absent from the wifi rows, is suspect if its info query timed out or it is a managed station without a link. For unavailable require an info timeout, not merely a missing link. Other listed states alone never justify a reset.
- info is either None (timeout) or captured iw text with a type line. link is None or text. A link starting with Connected followed by a space after trimming is associated. One blocked interface, a responsive non-managed mode (including AP and mesh) or an associated station protects that entire phy, even when another interface looks dead. Ignore stale link text if info timed out. A protected sibling phy does not protect other radios.

### One episode per phy

- Require evidence on two consecutive polls before acting. Use the alphabetically first current suspect interface on each qualifying phy, processing phys in name order. A poll with no qualifying evidence for a phy, including disappearance, ends only its episode. Handle confirmations across renames and changing evidence. Do not mutate the snapshots.
- Call reload(interface) at most once per phy per poll and space attempts by at least 120 seconds, including failures. Status 0 sends notify(phy, 'reloaded') once per episode. A success is not proof of recovery. Other statuses are silent except 69, a terminal refusal: notify(phy, 'failed') once and stop until a fresh episode.
- Stop after three attempts. If still suspect on the very next poll, notify(phy, 'failed') once, even during cooldown. Never give up on a radio that just recovered. Do not let one failure block another adapter.
