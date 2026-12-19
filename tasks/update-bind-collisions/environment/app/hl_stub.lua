-- Offline stand-in for Hyprland's Lua config API (hl.*).
--
-- It keeps the parts of Hyprland's behaviour that matter for keybindings and
-- touchpad gestures:
--   * hl.bind adds an action to a key. Several binds on one key all fire.
--   * hl.unbind removes every action on a key (silently if there is none).
--   * hl.gesture registers a gesture. A gesture whose fingers and direction are
--     already covered by an earlier one is rejected with a config error, the
--     same message Hyprland shows in its error banner. action = "unset" removes
--     the earlier gesture for those fingers and direction.
--   * Everything a bind or gesture would do is recorded as an "effect" string
--     instead of being run.

local M = {}

local MOD_ORDER = { "SUPER", "CTRL", "ALT", "SHIFT" }
local MOD_ALIASES = { SUPER = "SUPER", WIN = "SUPER", LOGO = "SUPER", MOD4 = "SUPER",
  CTRL = "CTRL", CONTROL = "CTRL", ALT = "ALT", MOD1 = "ALT", SHIFT = "SHIFT" }

function M.normalize(keys)
  local mods, key = {}, nil
  for part in tostring(keys):gmatch("[^+]+") do
    part = part:gsub("^%s+", ""):gsub("%s+$", "")
    local up = part:upper()
    if MOD_ALIASES[up] then
      mods[MOD_ALIASES[up]] = true
    elseif part ~= "" then
      key = up
    end
  end
  local out = {}
  for _, m in ipairs(MOD_ORDER) do
    if mods[m] then out[#out + 1] = m end
  end
  out[#out + 1] = key or "?"
  return table.concat(out, " + ")
end

local function serialize(v)
  local t = type(v)
  if t == "table" then
    if v.__dsp then
      return v.__dsp .. serialize(v.args or {})
    end
    local keys = {}
    for k in pairs(v) do keys[#keys + 1] = k end
    table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
    local parts = {}
    for _, k in ipairs(keys) do
      parts[#parts + 1] = tostring(k) .. "=" .. serialize(v[k])
    end
    return "{" .. table.concat(parts, ",") .. "}"
  elseif t == "function" then
    return "<fn>"
  elseif t == "string" then
    return v
  else
    return tostring(v)
  end
end
M.serialize = serialize

local state = {
  binds = {},      -- list of { key, dispatcher, opts, source }
  gestures = {},   -- list of { fingers, direction, action, spec, source }
  errors = {},
  effects = nil,   -- list while a key or gesture is being fired
  timers = {},
  configs = {},
}
M.state = state

local function caller_location(level)
  for l = level, level + 8 do
    local info = debug.getinfo(l, "Sl")
    if not info then break end
    if info.source:sub(1, 1) == "@" and not info.source:find("hl_stub.lua", 1, true)
      and not info.source:find("/helpers.lua", 1, true) then
      return info.source:sub(2):gsub("^.*/", "") .. ":" .. tostring(info.currentline)
    end
  end
  return "?"
end

local function record(effect)
  if state.effects then
    state.effects[#state.effects + 1] = effect
  end
end

local function dispatcher_effect(d)
  if type(d) == "table" and d.__dsp == "exec_cmd" then
    return "exec:" .. tostring(d.args and d.args[1])
  end
  return "dsp:" .. serialize(d)
end

local function run_dispatcher(d)
  if type(d) == "function" then
    d()
  elseif type(d) == "string" then
    record("exec:" .. d)
  else
    record(dispatcher_effect(d))
  end
end

-- hl.dsp.a.b(args) -> { __dsp = "a.b", args = args }
local function dsp_proxy(path)
  return setmetatable({}, {
    __index = function(_, name)
      return dsp_proxy(path and (path .. "." .. name) or name)
    end,
    __call = function(_, ...)
      local args = { ... }
      if #args == 1 and type(args[1]) == "table" then args = args[1] end
      return { __dsp = path, args = args }
    end,
  })
end

local DIRECTIONS = { left = true, right = true, up = true, down = true,
  horizontal = true, vertical = true, swipe = true, pinch = true,
  pinchin = true, pinchout = true }

local function covers(prev, new)
  if prev == new then return true end
  if prev == "horizontal" and (new == "left" or new == "right") then return true end
  if prev == "vertical" and (new == "up" or new == "down") then return true end
  return false
end

local hl = {}
hl.dsp = dsp_proxy(nil)

function hl.bind(keys, dispatcher, opts)
  if dispatcher == nil then
    error("hl.bind: missing dispatcher for " .. tostring(keys), 2)
  end
  state.binds[#state.binds + 1] = {
    key = M.normalize(keys),
    dispatcher = dispatcher,
    opts = opts or {},
    source = caller_location(3),
  }
end

function hl.unbind(keys)
  local key = M.normalize(keys)
  local kept = {}
  for _, b in ipairs(state.binds) do
    if b.key ~= key then kept[#kept + 1] = b end
  end
  state.binds = kept
end

function hl.gesture(spec)
  local fingers = tonumber(spec.fingers)
  local direction = tostring(spec.direction or ""):lower()
  local where = caller_location(3)
  if not fingers or not DIRECTIONS[direction] then
    state.errors[#state.errors + 1] = where .. ": hl.gesture: invalid fingers or direction"
    return
  end
  if spec.action == "unset" then
    local kept = {}
    for _, g in ipairs(state.gestures) do
      if not (g.fingers == fingers and g.direction == direction) then kept[#kept + 1] = g end
    end
    state.gestures = kept
    return
  end
  for _, g in ipairs(state.gestures) do
    if g.fingers == fingers and covers(g.direction, direction) then
      state.errors[#state.errors + 1] = string.format(
        "%s: hl.gesture: Gesture will be overshadowed by a previous gesture. Previous %s shadows new %s",
        where, g.direction:upper(), direction:upper())
      return
    end
  end
  state.gestures[#state.gestures + 1] = {
    fingers = fingers, direction = direction, action = spec.action, spec = spec, source = where,
  }
end

function hl.dispatch(d) run_dispatcher(d) end
function hl.exec_cmd(cmd) record("exec:" .. tostring(cmd)) end
function hl.timer(fn, _) state.timers[#state.timers + 1] = fn end
function hl.config(tbl) state.configs[#state.configs + 1] = tbl end
function hl.notify(_) end
function hl.get_active_window()
  return { class = "kitty", initial_class = "kitty", fullscreen = 0, fullscreen_client = 0, tags = {} }
end
function hl.get_active_monitor() return { name = "eDP-1" } end
function hl.get_monitor(name) if name == "eDP-1" then return { name = name } end end
function hl.get_cursor_pos() return { x = 0, y = 0 } end

M.hl = hl

-- Firing -----------------------------------------------------------------

local function settle()
  local guard = 0
  while #state.timers > 0 and guard < 100 do
    local pending = state.timers
    state.timers = {}
    for _, fn in ipairs(pending) do fn() end
    guard = guard + 1
  end
end

local function capture(fn)
  state.effects = {}
  local ok, err = pcall(fn)
  local out = state.effects
  state.effects = nil
  if not ok then out[#out + 1] = "error:" .. tostring(err) end
  return out
end

-- Press a key `times` times in a row, then let timers run.
function M.press(keys, times)
  local key = M.normalize(keys)
  return capture(function()
    for _ = 1, times or 1 do
      local snapshot = {}
      for _, b in ipairs(state.binds) do
        if b.key == key then snapshot[#snapshot + 1] = b end
      end
      for _, b in ipairs(snapshot) do run_dispatcher(b.dispatcher) end
    end
    settle()
  end)
end

function M.swipe(fingers, direction)
  fingers = tonumber(fingers)
  direction = tostring(direction):lower()
  return capture(function()
    for _, g in ipairs(state.gestures) do
      if g.fingers == fingers and covers(g.direction, direction) then
        if type(g.action) == "function" then
          g.action()
        else
          local extra = {}
          for k, v in pairs(g.spec) do
            if k ~= "fingers" and k ~= "direction" and k ~= "action" then extra[k] = v end
          end
          record("gesture:" .. tostring(g.action) .. serialize(extra))
        end
        break
      end
    end
    settle()
  end)
end

function M.keys()
  local seen, list = {}, {}
  for _, b in ipairs(state.binds) do
    if not seen[b.key] then
      seen[b.key] = true
      list[#list + 1] = b.key
    end
  end
  table.sort(list)
  return list
end

function M.binds_for(key)
  local out = {}
  for _, b in ipairs(state.binds) do
    if b.key == key then out[#out + 1] = b end
  end
  return out
end

return M
