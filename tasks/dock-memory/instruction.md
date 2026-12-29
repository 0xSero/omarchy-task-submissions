# My two identical monitors traded desks

On my Omarchy laptop, unplugging both external displays parks workspaces on the
laptop. I moved one workspace there myself while undocked. On reconnect, my
editor and notes swapped screens, and a later hotplug undid my manual choice.

Repair /app/desk.py. The synthetic hotplug hook calls reconcile(state, outputs,
moves) once per event and saves its JSON result across restarts. No actual
compositor is needed. Do not mutate any input.

* outputs maps current connector names to persistent monitor serials. Several
  monitors can share a model. A serial of "" is unknown. Connector names
  are reusable. The built-in eDP-1 is always present with a unique serial.
* state maps workspace names to {"home": serial, "now": connector}. All names
  are opaque strings. Keep exactly the existing workspaces and these two fields.
* Resolve each home on every event. A unique nonempty match wins. For an
  absent, blank or ambiguous home use eDP-1 temporarily. Parking never changes
  home. A current connector alone is not evidence of monitor identity.
* moves is an ordered list of [workspace, connector] user requests referring
  to the NEW outputs. Only existing workspaces and uniquely identifiable
  connected targets count. Last valid request wins. Remember a valid explicit
  move even if the workspace already appears on that connector.
* Return the resulting state. With no moves the same event must be idempotent.

Example: home "A" at DP-1; unplug → now eDP-1, home still "A". Explicitly
move to eDP-1 while parked → home becomes the laptop serial. Reconnect A
at DP-2 → this workspace remains on the laptop.
