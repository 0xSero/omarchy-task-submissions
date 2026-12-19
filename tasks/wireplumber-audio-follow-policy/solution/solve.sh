#!/bin/bash
set -eu

cat > /app/wireplumber/scripts/audio-follow.lua <<'LUA'
-- Omarchy audio policy: the default microphone follows the default output.
--
-- Loaded by WirePlumber 0.5 through
-- wireplumber.conf.d/51-omarchy-audio-follow.conf. Settings live in
-- lib/audio-follow-policy.lua. Hooks register only when WirePlumber's Lua API
-- is present, so the file can also be loaded outside WirePlumber.
--
-- Keep to the Lua 5.4 common subset and the wplua sandbox
-- (no _G, io, os.execute, loadfile or dofile).

local M = {}

local OVERRIDE_PRIORITY = 40000

local DEFAULTS = {
  follow_output = true,
  bluetooth_mic = "pods",
  unmute_on_switch = true,
  sticky_manual_override = true,
  preferred_source_tokens = { "mono-fallback", "input", "mic" },
}

local log = nil
if Log ~= nil then
  log = Log.open_topic("s-omarchy-audio-follow")
end

local function note(level, message)
  if log ~= nil then
    log[level](log, message)
  end
end

-- Policy ----------------------------------------------------------------------

function M.load_policy(loaded)
  local source = loaded
  if source == nil then
    local ok, result = pcall(require, "audio-follow-policy")
    if ok and type(result) == "table" then
      source = result
    else
      note("warning", "audio-follow-policy.lua not loaded, using defaults: " .. tostring(result))
      source = {}
    end
  end
  local policy = {}
  for key, value in pairs(DEFAULTS) do
    if source[key] == nil then
      policy[key] = value
    else
      policy[key] = source[key]
    end
  end
  return policy
end

-- Node classification ---------------------------------------------------------

local function starts_with(text, prefix)
  return type(text) == "string" and text:sub(1, #prefix) == prefix
end

local function ends_with(text, suffix)
  return type(text) == "string" and #text >= #suffix and text:sub(-#suffix) == suffix
end

local function present(value)
  return value ~= nil and tostring(value) ~= ""
end

local function number_prop(props, key)
  return tonumber(props[key]) or 0
end

function M.is_bluetooth_node(props)
  return starts_with(props["node.name"], "bluez_")
    or props["device.bus"] == "bluetooth"
    or starts_with(props["device.name"], "bluez_card.")
    or tostring(props["api.bluez5.internal"]) == "true"
end

function M.is_pods_source(props)
  return starts_with(props["node.name"], "pods_input.")
end

-- A capture node, not a sink or a sink monitor.
function M.is_microphone(props)
  return props["media.class"] ~= "Audio/Sink"
    and props["device.class"] ~= "monitor"
    and not ends_with(props["node.name"], ".monitor")
end

-- Safe as a fallback: a microphone that cannot pull Bluetooth into HFP or pick
-- an unrequested Pods mic.
function M.is_safe_fallback(props)
  return M.is_microphone(props)
    and not M.is_bluetooth_node(props)
    and not M.is_pods_source(props)
end

local function token_rank(name, tokens)
  local lowered = string.lower(name or "")
  for index, token in ipairs(tokens or {}) do
    if string.find(lowered, string.lower(token), 1, true) ~= nil then
      return index
    end
  end
  return #(tokens or {}) + 1
end

-- Sort key: preferred token first, then session and driver priority, then name.
local function better(a, b, tokens)
  local rank_a, rank_b = token_rank(a["node.name"], tokens), token_rank(b["node.name"], tokens)
  if rank_a ~= rank_b then
    return rank_a < rank_b
  end
  local session_a, session_b = number_prop(a, "priority.session"), number_prop(b, "priority.session")
  if session_a ~= session_b then
    return session_a > session_b
  end
  local driver_a, driver_b = number_prop(a, "priority.driver"), number_prop(b, "priority.driver")
  if driver_a ~= driver_b then
    return driver_a > driver_b
  end
  return tostring(a["node.name"]) < tostring(b["node.name"])
end

local function best_of(candidates, tokens)
  local best = nil
  for _, props in ipairs(candidates) do
    if best == nil or better(props, best, tokens) then
      best = props
    end
  end
  return best
end

local function find_available(available, name)
  if name == nil then
    return nil
  end
  for _, props in ipairs(available) do
    if props["node.name"] == name then
      return props
    end
  end
  return nil
end

-- Decisions -------------------------------------------------------------------

-- Never HFP, never a Pods mic nobody asked for: keep the current mic when it
-- is safe, else take the best safe mic. false clears an unsafe stock pick.
local function guard(state)
  local current = find_available(state.available, state.current_source)
  if current ~= nil and M.is_safe_fallback(current) then
    return current["node.name"], "guard-keep-current"
  end
  local safe = {}
  for _, props in ipairs(state.available) do
    if M.is_safe_fallback(props) then
      table.insert(safe, props)
    end
  end
  table.sort(safe, function(a, b)
    local session_a, session_b = number_prop(a, "priority.session"), number_prop(b, "priority.session")
    if session_a ~= session_b then
      return session_a > session_b
    end
    return number_prop(a, "priority.driver") > number_prop(b, "priority.driver")
  end)
  if safe[1] ~= nil then
    return safe[1]["node.name"], "guard-best-safe"
  end
  if state.proposed == nil then
    return nil, "no-source"
  end
  return false, "guard-no-safe-source"
end

-- When the output has no microphone of its own, stock WirePlumber's pick
-- stands when it is already safe. Bluetooth, Pods and internal SCO sources
-- can outrank the built-in mic, so they are replaced or cleared.
local function fallback(state)
  local proposed = find_available(state.available, state.proposed)
  if proposed ~= nil and M.is_safe_fallback(proposed) then
    return nil, "stock"
  end
  return guard(state)
end

local function pods_for(state, sink)
  local device_id = sink["device.id"]
  if not present(device_id) then
    return nil
  end
  for _, props in ipairs(state.available) do
    if M.is_pods_source(props) and M.is_microphone(props)
        and present(props["pods.device.id"])
        and tostring(props["pods.device.id"]) == tostring(device_id) then
      return props["node.name"]
    end
  end
  return nil
end

local function wired_mic_for(state, sink, tokens)
  local device_id, device_name = sink["device.id"], sink["device.name"]
  local matches = {}
  for _, props in ipairs(state.available) do
    if M.is_safe_fallback(props) then
      local same
      if present(device_id) then
        same = present(props["device.id"]) and tostring(props["device.id"]) == tostring(device_id)
      else
        same = present(device_name) and props["device.name"] == device_name
      end
      if same then
        table.insert(matches, props)
      end
    end
  end
  local best = best_of(matches, tokens)
  return best and best["node.name"]
end

-- Choose the default microphone.
--
-- state: available (array of node property tables), proposed (stock pick),
-- actual_sink, configured_sink, current_source, sink (output properties),
-- manual_override ({ mic, for_sink }).
--
-- Returns the node name to select, nil to keep stock WirePlumber's pick, or
-- false to clear the default; and a reason.
function M.select_source(state, policy)
  if not policy.follow_output then
    return nil, "follow-output-off"
  end
  state.available = state.available or {}

  local configured, actual = state.configured_sink, state.actual_sink
  if starts_with(configured, "bluez_") and actual ~= configured then
    return guard(state)
  end

  local manual = state.manual_override
  if policy.sticky_manual_override and manual ~= nil and actual ~= nil
      and manual.for_sink == actual and find_available(state.available, manual.mic) ~= nil then
    return manual.mic, "manual-override"
  end

  local sink = state.sink
  if sink == nil then
    return fallback(state)
  end

  if M.is_bluetooth_node(sink) then
    if policy.bluetooth_mic == "pods" then
      local pods = pods_for(state, sink)
      if pods ~= nil then
        return pods, "pods"
      end
    end
    return fallback(state)
  end

  local wired = wired_mic_for(state, sink, policy.preferred_source_tokens)
  if wired ~= nil then
    return wired, "same-device"
  end
  return fallback(state)
end

-- Session state ---------------------------------------------------------------

function M.new_state()
  return {
    last_sink_name = nil,
    last_sink_props = nil,
    manual_override = nil,
    last_default_source = nil,
    default_source_initialized = false,
  }
end

-- A new output ends any manual microphone pick.
function M.on_sink_selected(session, name, props)
  if name ~= session.last_sink_name then
    session.manual_override = nil
  end
  session.last_sink_name = name
  session.last_sink_props = props
end

-- Record a manual pick once the first output is known; ignore boot replay.
-- A cleared pick (wpctl clear-default) ends the override. With output
-- following or sticky picks off, nothing is recorded.
function M.on_configured_source(session, mic, policy)
  if mic == nil then
    session.manual_override = nil
    return false
  end
  if policy ~= nil and not (policy.follow_output and policy.sticky_manual_override) then
    return false
  end
  if session.last_sink_name == nil then
    return false
  end
  session.manual_override = { mic = mic, for_sink = session.last_sink_name }
  return true
end

-- True when the stored pick in default.configured.audio.source is stale and
-- must be cleared: the policy chose another mic for a reason other than the
-- manual override. WirePlumber drops a metadata write that repeats the
-- current value, so without the clear a re-pick of the same mic is lost.
function M.should_clear_configured_source(configured, chosen, reason)
  return configured ~= nil and chosen ~= nil and reason ~= "manual-override"
    and chosen ~= configured
end

-- True when the default microphone changed to another node after startup.
-- Startup ends at the first microphone seen, so a mic that comes back after
-- all mics were gone counts as a switch.
function M.on_default_source(session, policy, name)
  local last, initialized = session.last_default_source, session.default_source_initialized
  session.last_default_source = name
  if name ~= nil then
    session.default_source_initialized = true
  end
  return policy.unmute_on_switch == true and initialized == true and name ~= nil and name ~= last
end

-- WirePlumber hooks -----------------------------------------------------------

M.policy = M.load_policy()
M.session = M.new_state()

if SimpleEventHook ~= nil then
  local FINDERS = {
    "default-nodes/find-selected-default-node",
    "default-nodes/find-stored-default-node",
    "default-nodes/find-best-default-node",
  }

  local nodes_om = ObjectManager { Interest { type = "node" } }
  nodes_om:activate()

  local function find_node(name)
    if name == nil then
      return nil
    end
    return nodes_om:lookup { Constraint { "node.name", "=", name } }
  end

  local function default_metadata(event)
    local om = event:get_source():call("get-object-manager", "metadata")
    return om:lookup { Constraint { "metadata.name", "=", "default" } }
  end

  local function json_name(raw)
    if raw == nil or raw == "" then
      return nil
    end
    local ok, parsed = pcall(function() return Json.Raw(raw):parse() end)
    if ok and type(parsed) == "table" then
      local name = parsed.name
      if name == "" then
        return nil
      end
      return name
    end
    return nil
  end

  local function metadata_name(metadata, key)
    if metadata == nil then
      return nil
    end
    return json_name(metadata:find(0, key))
  end

  local function available_nodes(event)
    local raw = event:get_data("available-nodes")
    return (raw and raw:parse()) or {}
  end

  SimpleEventHook {
    name = "default-nodes/omarchy-track-sink",
    after = FINDERS,
    before = { "default-nodes/apply-default-node" },
    interests = {
      EventInterest {
        Constraint { "event.type", "=", "select-default-node" },
        Constraint { "default-node.type", "=", "audio.sink" },
      },
    },
    execute = function(event)
      local name = event:get_data("selected-node")
      M.on_sink_selected(M.session, name, find_available(available_nodes(event), name))
    end,
  }:register()

  SimpleEventHook {
    name = "default-nodes/omarchy-follow-output",
    after = FINDERS,
    before = { "default-nodes/apply-default-node" },
    interests = {
      EventInterest {
        Constraint { "event.type", "=", "select-default-node" },
        Constraint { "default-node.type", "=", "audio.source" },
      },
    },
    execute = function(event)
      local policy = M.policy
      if not policy.follow_output then
        return
      end
      local metadata = default_metadata(event)
      local actual_sink = metadata_name(metadata, "default.audio.sink")
      local sink = nil
      if actual_sink ~= nil and actual_sink == M.session.last_sink_name then
        sink = M.session.last_sink_props
      end
      if sink == nil then
        local node = find_node(actual_sink)
        sink = node and node.properties
      end
      local configured_source = metadata_name(metadata, "default.configured.audio.source")
      local chosen, reason = M.select_source({
        available = available_nodes(event),
        proposed = event:get_data("selected-node"),
        actual_sink = actual_sink,
        configured_sink = metadata_name(metadata, "default.configured.audio.sink"),
        current_source = metadata_name(metadata, "default.audio.source"),
        sink = sink,
        manual_override = M.session.manual_override,
      }, policy)
      if chosen == nil then
        return
      end
      note("info", "audio.source -> " .. tostring(chosen) .. " (" .. reason .. ")")
      if M.should_clear_configured_source(configured_source, chosen, reason) then
        note("info", "clearing stale configured mic " .. configured_source)
        metadata:set(0, "default.configured.audio.source", nil, nil)
      end
      if chosen == false then
        event:set_data("selected-node", nil)
      else
        event:set_data("selected-node", chosen)
      end
      event:set_data("selected-node-priority", OVERRIDE_PRIORITY)
    end,
  }:register()

  SimpleEventHook {
    name = "default-nodes/omarchy-track-manual-source",
    interests = {
      EventInterest {
        Constraint { "event.type", "=", "metadata-changed" },
        Constraint { "metadata.name", "=", "default" },
        Constraint { "event.subject.key", "=", "default.configured.audio.source" },
      },
    },
    execute = function(event)
      local mic = json_name(event:get_properties()["event.subject.value"])
      if M.on_configured_source(M.session, mic, M.policy) then
        note("info", "manual mic " .. mic .. " holds until the output changes")
      end
    end,
  }:register()

  SimpleEventHook {
    name = "default-nodes/omarchy-unmute-on-switch",
    interests = {
      EventInterest {
        Constraint { "event.type", "=", "metadata-changed" },
        Constraint { "metadata.name", "=", "default" },
        Constraint { "event.subject.key", "=", "default.audio.source" },
      },
    },
    execute = function(event)
      local name = json_name(event:get_properties()["event.subject.value"])
      if not M.on_default_source(M.session, M.policy, name) then
        return
      end
      local node, mixer = find_node(name), Plugin.find("mixer-api")
      if node == nil or mixer == nil then
        return
      end
      local id = node["bound-id"]
      local volume = mixer:call("get-volume", id)
      if volume and volume.mute == true then
        note("info", "unmuting " .. name .. " after switch")
        mixer:call("set-volume", id, { mute = false })
      end
    end,
  }:register()
end

return M
LUA

cat > /app/wireplumber/wireplumber.conf.d/51-omarchy-audio-follow.conf <<'CONF'
# The default microphone follows the default output.
# Script: /app/wireplumber/scripts/audio-follow.lua
# Settings: /app/wireplumber/scripts/lib/audio-follow-policy.lua
# Reload after edits with: systemctl --user restart wireplumber.service

wireplumber.components = [
  {
    name = audio-follow.lua, type = script/lua
    provides = hooks.default-nodes.omarchy-audio-follow
    requires = [ metadata.default, api.mixer ]
  }
]

wireplumber.profiles = {
  main = {
    hooks.default-nodes.omarchy-audio-follow = required
  }
}
CONF
