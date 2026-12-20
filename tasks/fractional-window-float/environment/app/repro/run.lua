local scenario = dofile(arg[1])
dofile("/app/repro/hypr-fixture.lua")

local windows = {}
for _, spec in ipairs(scenario.windows) do
  local name, workspace = spec.name, spec.workspace or 1
  windows[name] = window(name, workspace, spec)
end
require("default.hypr.workspace-layouts")

local function dump(stage)
  for _, spec in ipairs(scenario.windows) do
    local w = windows[spec.name]
    print(table.concat({
      stage, spec.name, w.at.x, w.at.y, w.size.x, w.size.y,
      w.floating and 1 or 0, w.centered and 1 or 0, w.fullscreen or 0,
    }, "\t"))
  end
end

if not scenario.saved then o.workspace_mode({ workspace = "1", mode = "floating" }) end
dump("float")
if scenario.reload then
  dofile("/app/default/hypr/bootstrap.lua")
  require("default.hypr.workspace-layouts")
  dump("reload")
end
o.workspace_mode({ workspace = "1", mode = "dwindle" })
dump("tile")
