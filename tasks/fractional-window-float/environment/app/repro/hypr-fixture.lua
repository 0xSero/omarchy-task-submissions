local all = {}
local subscriptions = {}
local plugin_loads = 0
local titlebar_config = nil
local buttons = {}
local config = { ["decoration.shadow.enabled"] = false }
local rules = {}
local placed = {}
local active = { id = 1 }
local titlebars_installed = os.getenv("TITLEBARS_INSTALLED") == "1"

local monitor = { width = 2560, height = 1440, scale = 1, transform = 0, reserved = { left = 0, right = 0, top = 30, bottom = 0 } }

function window(address, workspace, options)
  options = options or {}
  local created = {
    address = address,
    floating = options.floating or false,
    fullscreen = options.fullscreen or 0,
    pinned = options.pinned or false,
    group = options.group,
    tags = options.tags or {},
    workspace = { id = workspace },
    monitor = options.monitor or monitor,
    at = options.at or { x = 0, y = 30 },
    size = options.size or { x = 2560, y = 1410 },
  }
  table.insert(all, created)
  return created
end

function has_tag(target, tag)
  for _, held in ipairs(target.tags) do
    if held == tag then
      return true
    end
  end
  return false
end

local real_open = io.open
io.open = function(path, mode)
  if path == "/usr/lib/omarchy-hyprland-titlebars/titlebars.so" then
    return titlebars_installed and { close = function() end } or nil
  end
  return real_open(path, mode)
end

hl = {
  workspace_rule = function() end,
  window_rule = function(rule) table.insert(rules, rule) end,
  get_workspace_windows = function(selector)
    local found = {}
    for _, candidate in ipairs(all) do
      if tostring(candidate.workspace.id) == tostring(selector) then
        table.insert(found, candidate)
      end
    end
    return found
  end,
  get_windows = function(filter)
    local found = {}
    for _, candidate in ipairs(all) do
      if not filter or (filter.tag and has_tag(candidate, filter.tag)) then
        table.insert(found, candidate)
      end
    end
    return found
  end,
  dispatch = function(action)
    local target = action.window
    if action.kind == "place" then
      placed[target.address] = true
      if action.center then
        local mon = target.monitor
        local width = math.floor(mon.width / mon.scale + 0.5)
        local height = math.floor(mon.height / mon.scale + 0.5)
        if (mon.transform or 0) % 2 == 1 then width, height = height, width end
        local pad = mon.reserved or {}
        local left, right = pad.left or 0, pad.right or 0
        local top, bottom = pad.top or 0, pad.bottom or 0
        target.at = {
          x = (mon.x or 0) + left + math.floor((width - left - right - target.size.x) / 2),
          y = (mon.y or 0) + top + math.floor((height - top - bottom - target.size.y) / 2),
        }
        target.centered = true
      elseif action.relative then
        target.at = { x = target.at.x + action.x, y = target.at.y + action.y }
      else
        target[action.geometry] = { x = action.x, y = action.y }
      end
    elseif action.kind == "fullscreen" then
      if action.mode == "maximized" then
        target.fullscreen = action.action == "unset" and 0 or 1
      end
    elseif action.tag then
      local name = action.tag:sub(2)
      if action.tag:sub(1, 1) == "+" then
        if not has_tag(target, name) then
          table.insert(target.tags, name)
        end
      else
        for index, held in ipairs(target.tags) do
          if held == name then
            table.remove(target.tags, index)
            break
          end
        end
      end
    else
      if target.floating == (action.action == "on") then return end
      target.floating = action.action == "on"
      for _, peer in ipairs(all) do
        if peer ~= target and peer.workspace.id == target.workspace.id then
          if target.group and peer.group == target.group then
            peer.floating = target.floating
          end
          -- Hyprland can reflow a still-tiled peer as a window leaves.
          if target.floating and (not peer.floating or (target.group and peer.group == target.group)) then
            peer.at = { x = peer.at.x + 43, y = peer.at.y }
            peer.size = { x = peer.size.x - 17, y = peer.size.y }
          end
        end
      end
    end
  end,
  dsp = {
    window = {
      float = function(spec) return spec end,
      tag = function(spec) return spec end,
      resize = function(spec) spec.kind = "place" spec.geometry = "size" return spec end,
      center = function(spec) spec.kind = "place" spec.center = true return spec end,
      move = function(spec) spec.kind = "place" spec.geometry = "at" return spec end,
      fullscreen = function(spec) spec.kind = "fullscreen" return spec end,
    },
  },
  on = function(event, callback)
    subscriptions[event] = subscriptions[event] or {}
    table.insert(subscriptions[event], callback)
  end,
  timer = function(callback) callback() end,
  get_active_workspace = function() return active end,
  get_config = function(key) return config[key] end,
  config = function(values)
    if values.plugin then
      titlebar_config = values.plugin.hyprbars
      return
    end
    local function flatten(prefix, options)
      for key, value in pairs(options) do
        if type(value) == "table" then
          flatten(prefix .. key .. ".", value)
        else
          config[prefix .. key] = value
        end
      end
    end
    flatten("", values)
  end,
  plugin = {
    load = function(path)
      plugin_loads = plugin_loads + 1
      assert(path == "/usr/lib/omarchy-hyprland-titlebars/titlebars.so", "the titlebars were loaded from the wrong place")
      if os.getenv("TITLEBARS_LOADED") == "1" then
        hl.plugin.hyprbars = { add_button = function(button) table.insert(buttons, button) end }
      end
    end,
  },
}

-- An already running Hyprland instance keeps its titlebar plugin on reload.
if os.getenv("TITLEBARS_LOADED") == "1" then
  hl.plugin.hyprbars = { add_button = function(button) table.insert(buttons, button) end }
end

function state()
  return {
    plugin_loads = plugin_loads,
    titlebar_config = titlebar_config,
    buttons = buttons,
    config = config,
    rules = rules,
    placed = placed,
    subscriptions = subscriptions,
    active = active,
  }
end

function latest_open_rule(index)
  local found
  for _, rule in ipairs(rules) do
    if rule.name == "omarchy-floating-open-" .. tostring(index or 1) then
      found = rule
    end
  end
  return found
end

dofile(os.getenv("OMARCHY_PATH") .. "/default/hypr/bootstrap.lua")
require("default.hypr.helpers")
