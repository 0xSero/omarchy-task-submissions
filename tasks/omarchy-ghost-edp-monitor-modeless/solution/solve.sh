#!/bin/bash
set -eu

python3 - <<'PY'
from pathlib import Path

modeless = Path("/app/bin/omarchy-hyprland-monitor-modeless")
old_modeless = """# Exits 0 modeless, 1 not, 2 when the compositor cannot say. Nothing fires an
# event for this state, so a caller that gave up on an unanswered query would
# leave the screen black for good.
monitors=$(hyprctl monitors all -j 2>/dev/null) || exit 2

state=$(jq 'if any(.[]; .disabled != true and (.width == 0 or .height == 0)) then 0 else 1 end' \\
  <<<"$monitors" 2>/dev/null)
"""
new_modeless = """# Dual-GPU laptops with a display mux (e.g. MacBookPro16,1 with force_igd=1)
# leave the unmuxed GPU's eDP connector reported as connected at 0x0 with no
# modes and no EDID identity alongside a real internal panel (enabled or
# disabled in clamshell). Reloading Hyprland can never bring modes to that
# ghost connector, so skip it when a real internal panel exists.
#
# Exits 0 modeless, 1 not, 2 when the compositor cannot say. Nothing fires an
# event for this state, so a caller that gave up on an unanswered query would
# leave the screen black for good.
monitors=$(hyprctl monitors all -j 2>/dev/null) || exit 2

state=$(jq '
  def internal: test("^(eDP|LVDS|DSI)-");
  def present: . != null and . != "";
  def ghost:
    (.name | internal) and
    ((.width // 0) == 0) and
    ((.height // 0) == 0) and
    ((.availableModes // []) | length == 0) and
    (.description | present | not) and
    (.make | present | not) and
    (.model | present | not);
  def real_internal: (.name | internal) and (ghost | not);
  (any(.[]; real_internal)) as $has_real_internal |
  if any(.[]; .disabled != true and (.width == 0 or .height == 0) and (($has_real_internal and ghost) | not)) then 0 else 1 end
' <<<"$monitors" 2>/dev/null)
"""
text = modeless.read_text()
if old_modeless not in text:
    raise SystemExit("unexpected omarchy-hyprland-monitor-modeless content")
modeless.write_text(text.replace(old_modeless, new_modeless, 1))

lua = Path("/app/default/hypr/monitor-workspaces.lua")
old_lua = """local function internal(monitor)
  return monitor.name:match("^eDP") or monitor.name:match("^LVDS") or monitor.name:match("^DSI")
end

-- The monitors that show workspaces of their own. `gone` names one Hyprland
-- still lists while it reports the monitor's removal.
local function connected(gone)
  local monitors = {}

  for _, monitor in ipairs(hl.get_monitors()) do
    if not monitor.is_mirror and monitor.name ~= gone then
      monitors[#monitors + 1] = monitor
    end
  end
"""
new_lua = """local function internal(monitor)
  return monitor.name:match("^eDP") or monitor.name:match("^LVDS") or monitor.name:match("^DSI")
end

-- An unmuxed dual-GPU internal connector arrives at 0x0 with no identity or modes.
-- Never allocate a workspace block to it when at least one real monitor exists.
local function ghost(monitor)
  if internal(monitor)
    and monitor.width == 0 and monitor.height == 0
    and (monitor.description or "") == ""
  then
    local modes = monitor.available_modes
    return modes ~= nil and #modes == 0
  end

  return false
end

-- The monitors that show workspaces of their own. `gone` names one Hyprland
-- still lists while it reports the monitor's removal.
local function connected(gone)
  local candidates = {}
  local has_real = false

  for _, monitor in ipairs(hl.get_monitors()) do
    if not monitor.is_mirror and monitor.name ~= gone then
      candidates[#candidates + 1] = monitor
      if not ghost(monitor) then
        has_real = true
      end
    end
  end

  local monitors = {}
  for _, monitor in ipairs(candidates) do
    if not has_real or not ghost(monitor) then
      monitors[#monitors + 1] = monitor
    end
  end
"""
text = lua.read_text()
if old_lua not in text:
    raise SystemExit("unexpected monitor-workspaces.lua content")
lua.write_text(text.replace(old_lua, new_lua, 1))
PY
