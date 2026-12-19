-- Shared helpers for Hyprland Lua configuration.

o = o or {}

local function shell_quote(value)
  return "'" .. tostring(value):gsub("'", "'\\''") .. "'"
end

o.shell_quote = shell_quote

local function command_from(value)
  if type(value) ~= "table" or value.__dsp then
    return value
  end

  if value.omarchy then
    return "omarchy-launch-" .. value.omarchy
  elseif value.menu then
    return "omarchy-menu toggle " .. shell_quote(value.menu)
  elseif value.panel then
    return "omarchy-shell shell toggle " .. shell_quote(value.panel)
  elseif value.tui then
    return "omarchy-launch-tui " .. value.tui
  elseif value.webapp then
    return "omarchy-launch-webapp " .. shell_quote(value.webapp)
  elseif value.launch and value.focus then
    return "omarchy-launch-or-focus " .. shell_quote(value.focus) .. " " .. shell_quote("uwsm-app -- " .. value.launch)
  elseif value.launch then
    return "uwsm-app -- " .. value.launch
  end

  return value
end

-- Add an action to a key. Hyprland keeps every action bound to a key and runs
-- them all, so binding a key that already has an action adds a second one.
function o.bind(keys, description, dispatcher, options)
  local opts = options or {}

  if description then
    opts.description = description
  end

  dispatcher = command_from(dispatcher)

  if type(dispatcher) == "string" then
    dispatcher = hl.dsp.exec_cmd(dispatcher)
  end

  hl.bind(keys, dispatcher, opts)
end

-- Replace whatever a key does.
function o.rebind(keys, description, dispatcher, options)
  hl.unbind(keys)
  o.bind(keys, description, dispatcher, options)
end

function o.window(_, _) end
