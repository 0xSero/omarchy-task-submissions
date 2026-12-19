-- Omarchy Hyprland setup: helpers and defaults. Don't edit these directly;
-- they are replaced on every update. Override them in ~/.config/hypr.

require("default.hypr.helpers")

if _G.omarchy_default_bindings ~= false then
  require("default.hypr.bindings.tiling")
  require("default.hypr.bindings.utilities")
  require("default.hypr.bindings.applications")
end
if _G.omarchy_default_gestures ~= false then
  require("default.hypr.gestures")
end
