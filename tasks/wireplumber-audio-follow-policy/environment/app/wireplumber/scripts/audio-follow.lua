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

function M.is_microphone(props)
  return props["media.class"] ~= "Audio/Sink"
end

function M.is_safe_fallback(props)
  return M.is_microphone(props)
    and not M.is_bluetooth_node(props)
    and not M.is_pods_source(props)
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

local function pods_for(state, sink)
  local device_id = sink["device.id"]
  if not present(device_id) then
    return nil
  end
  for _, props in ipairs(state.available) do
    if M.is_pods_source(props)
        and props["pods.device.id"] == device_id then
      return props["node.name"]
    end
  end
  -- Fall back to the headset microphone when Pods is not available.
  for _, props in ipairs(state.available) do
    if M.is_bluetooth_node(props)
        and props["device.id"] == device_id
        and props["media.class"] ~= "Audio/Sink" then
      return props["node.name"]
    end
  end
  return nil
end

local function wired_mic_for(state, sink, tokens)
  local device_id, device_name = sink["device.id"], sink["device.name"]
  for _, props in ipairs(state.available) do
    if props["media.class"] ~= "Audio/Sink" then
      local same
      if present(device_id) then
        same = props["device.id"] == device_id
      else
        same = present(device_name) and props["device.name"] == device_name
      end
      if same then
        return props["node.name"]
      end
    end
  end
  return nil
end

-- Choose the default microphone.
function M.select_source(state, policy)
  if not policy.follow_output then
    return nil, "follow-output-off"
  end
  state.available = state.available or {}

  local manual = state.manual_override
  if policy.sticky_manual_override and manual ~= nil
      and find_available(state.available, manual.mic) ~= nil then
    return manual.mic, "manual-override"
  end

  local sink = state.sink
  if sink == nil then
    return nil, "stock"
  end

  if M.is_bluetooth_node(sink) then
    if policy.bluetooth_mic == "pods" then
      local pods = pods_for(state, sink)
      if pods ~= nil then
        return pods, "pods"
      end
    end
    return nil, "stock"
  end

  local wired = wired_mic_for(state, sink, policy.preferred_source_tokens)
  if wired ~= nil then
    return wired, "same-device"
  end
  return nil, "stock"
end

-- Session state ---------------------------------------------------------------

function M.new_state()
  return {
    last_sink_name = nil,
    last_sink_props = nil,
    manual_override = nil,
    last_default_source = nil,
  }
end

function M.on_sink_selected(session, name, props)
  session.manual_override = nil
  session.last_sink_name = name
  session.last_sink_props = props
end

function M.on_configured_source(session, mic)
  if mic == nil then
    return false
  end
  session.manual_override = { mic = mic }
  return true
end

function M.on_default_source(session, policy, name)
  session.last_default_source = name
  return policy.unmute_on_switch == true and name ~= nil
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
      return parsed.name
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
      if M.on_configured_source(M.session, mic) then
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
