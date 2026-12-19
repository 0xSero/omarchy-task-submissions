"""Behavioral verifier for the WirePlumber audio follow policy.

Runs the production Lua script under lua5.4 against a mock WirePlumber 0.5
API, drives the registered hooks, and checks the public behavior. No internal
Lua helper names are assumed.
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(os.environ.get("AUDIO_FOLLOW_SCRIPT", "/app/wireplumber/scripts/audio-follow.lua"))
LIB_DIR = Path(os.environ.get("AUDIO_FOLLOW_LIB_DIR", "/app/wireplumber/scripts/lib"))
CONF = Path(
    os.environ.get(
        "AUDIO_FOLLOW_CONF",
        "/app/wireplumber/wireplumber.conf.d/51-omarchy-audio-follow.conf",
    )
)


def lua_bin() -> str:
    explicit = os.environ.get("LUA_BIN")
    if explicit:
        return explicit
    for name in ("lua5.4", "lua5.5", "lua"):
        found = shutil.which(name)
        if found:
            return found
    return "lua5.4"


def lua_string(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


PRELUDE = r"""
local function shallow_copy(t)
  local out = {}
  for k, v in pairs(t) do out[k] = v end
  return out
end

function check(cond, label)
  if not cond then error(label or "check failed", 2) end
end

function eq(actual, expected, label)
  if actual ~= expected then
    error(string.format("%s: got %s, want %s", label or "value", tostring(actual), tostring(expected)), 2)
  end
end

fake = {
  hooks = {},
  hooks_by_name = {},
  metadata = {},
  nodes = {},
  volumes = {},
  mixer_calls = {},
  metadata_writes = {},
}

function fake.json_name(name)
  return '{"name":"' .. name .. '"}'
end

function fake.set_metadata(key, name)
  if name == nil then
    fake.metadata[key] = nil
  else
    fake.metadata[key] = fake.json_name(name)
  end
end

fake.metadata_object = {
  find = function(_, subject, key) return fake.metadata[key] end,
  set = function(_, subject, key, kind, value)
    table.insert(fake.metadata_writes, {
      subject = subject,
      key = key,
      kind = kind,
      value = value,
      has_value = value ~= nil,
    })
    if value == nil then
      fake.metadata[key] = nil
    else
      fake.metadata[key] = value
    end
  end,
}
fake.metadata_om = { lookup = function(_, query) return fake.metadata_object end }

function fake.add_node(props, bound_id)
  local name = props["node.name"]
  check(type(name) == "string", "add_node needs node.name")
  local node = { properties = props }
  if bound_id ~= nil then
    node["bound-id"] = bound_id
  end
  fake.nodes[name] = node
  return props
end

function fake.set_volume(bound_id, mute, volume)
  fake.volumes[bound_id] = { mute = mute, volume = volume }
end

function fake.copy_value(value)
  if type(value) ~= "table" then return value end
  local out = {}
  for k, v in pairs(value) do out[k] = fake.copy_value(v) end
  return out
end

fake.mixer = {
  call = function(_, method, id, arg)
    local recorded = { method = method, id = id }
    if arg ~= nil then recorded.arg = fake.copy_value(arg) end
    table.insert(fake.mixer_calls, recorded)
    if method == "get-volume" then
      local v = fake.volumes[id]
      if v == nil then return nil end
      return { mute = v.mute, volume = v.volume }
    elseif method == "set-volume" then
      local v = fake.volumes[id]
      if v == nil then v = {}; fake.volumes[id] = v end
      if type(arg) == "table" then
        if arg.mute ~= nil then v.mute = arg.mute end
        if arg.volume ~= nil then v.volume = arg.volume end
      end
    end
    return nil
  end,
}

function fake.calls_of(method)
  local out = {}
  for _, call in ipairs(fake.mixer_calls) do
    if call.method == method then table.insert(out, call) end
  end
  return out
end

function fake.count_method(method)
  return #fake.calls_of(method)
end

function fake.assert_no_metadata_writes(label)
  if #fake.metadata_writes ~= 0 then
    local w = fake.metadata_writes[1]
    error((label or "metadata writes") .. ": unexpected write to " .. tostring(w.key), 2)
  end
end

local function constraint_value(interest, key)
  if type(interest) ~= "table" then return nil end
  for _, c in ipairs(interest) do
    if type(c) == "table" and c[1] == key then
      return c[3]
    end
  end
  return nil
end

local function interest_matches(interest, props)
  if type(interest) ~= "table" then return false end
  for _, c in ipairs(interest) do
    if type(c) == "table" and c[1] ~= nil then
      local key, op, want = c[1], c[2], c[3]
      if op == "=" or op == "==" then
        if props[key] ~= want then return false end
      elseif op == "!=" or op == "~=" then
        if props[key] == want then return false end
      end
    end
  end
  return true
end

local function spec_matches(spec, props)
  if type(spec.interests) ~= "table" then return false end
  for _, interest in ipairs(spec.interests) do
    if interest_matches(interest, props) then return true end
  end
  return false
end

fake.hook_matches = spec_matches
fake.constraint_value = constraint_value

function fake.dispatch(props, data)
  local event = {
    get_data = function(_, key) return data[key] end,
    set_data = function(_, key, value) data[key] = value end,
    get_properties = function() return props end,
    get_source = function()
      return {
        call = function(_, method, name)
          if method == "get-object-manager" and name == "metadata" then
            return fake.metadata_om
          end
          return nil
        end,
      }
    end,
  }
  for _, spec in ipairs(fake.hooks) do
    if spec_matches(spec, props) then
      local fn = spec.execute
      if type(fn) == "function" then fn(event) end
    end
  end
  return event, data
end

function fake.select_sink(available, selected)
  local props = {
    ["event.type"] = "select-default-node",
    ["default-node.type"] = "audio.sink",
  }
  local data = {
    ["available-nodes"] = { parse = function() return available end },
    ["selected-node"] = selected,
    ["selected-node-priority"] = 1000,
  }
  fake.dispatch(props, data)
  local result = data["selected-node"]
  if result ~= nil then
    local raw = fake.json_name(result)
    fake.metadata["default.audio.sink"] = raw
    fake.metadata["default.configured.audio.sink"] = raw
  end
  return result, data["selected-node-priority"]
end

function fake.select_source(available, proposed)
  local props = {
    ["event.type"] = "select-default-node",
    ["default-node.type"] = "audio.source",
  }
  local data = {
    ["available-nodes"] = { parse = function() return available end },
    ["selected-node"] = proposed,
    ["selected-node-priority"] = 1000,
  }
  fake.dispatch(props, data)
  return data["selected-node"], data["selected-node-priority"]
end

function fake.emit_metadata(key, name)
  local raw = nil
  if name ~= nil then raw = fake.json_name(name) end
  if raw == nil then
    fake.metadata[key] = nil
  else
    fake.metadata[key] = raw
  end
  local props = {
    ["event.type"] = "metadata-changed",
    ["metadata.name"] = "default",
    ["event.subject.key"] = key,
    ["event.subject.value"] = raw,
  }
  return fake.dispatch(props, {})
end

function Constraint(spec) return spec end
function Interest(spec) return spec end
function EventInterest(spec) return spec end

Log = {
  open_topic = function()
    return {
      info = function() end,
      warning = function() end,
      debug = function() end,
      error = function() end,
    }
  end,
}

Json = {
  Raw = function(raw)
    return {
      parse = function()
        local name = string.match(raw or "", '"name"%s*:%s*"([^"]*)"')
        if name == nil then error("invalid json") end
        return { name = name }
      end,
    }
  end,
}

function ObjectManager(_)
  return {
    activate = function() end,
    lookup = function(_, query)
      local wanted = nil
      local function walk(t)
        if type(t) ~= "table" then return end
        if t[1] == "node.name" then wanted = t[3] end
        for _, v in pairs(t) do
          if type(v) == "table" then walk(v) end
        end
      end
      walk(query)
      if wanted == nil then return nil end
      return fake.nodes[wanted]
    end,
  }
end

Plugin = {
  find = function(name)
    if name == "mixer-api" then return fake.mixer end
    return nil
  end,
}

function SimpleEventHook(spec)
  if type(spec) ~= "table" then error("SimpleEventHook expects a table") end
  return {
    register = function()
      table.insert(fake.hooks, spec)
      if spec.name ~= nil then fake.hooks_by_name[spec.name] = spec end
    end,
  }
end

-- Synthetic nodes. String properties unless a test says otherwise.
BUILTIN_SPEAKER = {
  ["node.name"] = "alsa_output.pci-0000_00_1f.3.HiFi__Speaker__sink",
  ["media.class"] = "Audio/Sink",
  ["device.id"] = "40",
  ["device.name"] = "alsa_card.pci-0000_00_1f.3",
  ["device.bus"] = "pci",
}
BUILTIN_MIC = {
  ["node.name"] = "alsa_input.pci-0000_00_1f.3.HiFi__Mic__source",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "40",
  ["device.name"] = "alsa_card.pci-0000_00_1f.3",
  ["priority.session"] = "1728",
}
DOCK_SINK = {
  ["node.name"] = "alsa_output.usb-Generic_USB-C_Dock_Audio-00.analog-stereo",
  ["media.class"] = "Audio/Sink",
  ["device.id"] = "51",
  ["device.name"] = "alsa_card.usb-Generic_USB-C_Dock_Audio-00",
  ["device.bus"] = "usb",
}
DOCK_MIC = {
  ["node.name"] = "alsa_input.usb-Generic_USB-C_Dock_Audio-00.mono-fallback",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["device.name"] = "alsa_card.usb-Generic_USB-C_Dock_Audio-00",
  ["priority.session"] = "1500",
}
DOCK_ANALOG = {
  ["node.name"] = "alsa_input.usb-Generic_USB-C_Dock_Audio-00.analog-stereo",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["device.name"] = "alsa_card.usb-Generic_USB-C_Dock_Audio-00",
  ["priority.session"] = "1900",
}
DOCK_MONITOR = {
  ["node.name"] = "alsa_output.usb-Generic_USB-C_Dock_Audio-00.analog-stereo.monitor",
  ["media.class"] = "Audio/Source",
  ["device.class"] = "monitor",
  ["device.id"] = "51",
  ["device.name"] = "alsa_card.usb-Generic_USB-C_Dock_Audio-00",
  ["priority.session"] = "2500",
}
HEADSET_SINK = {
  ["node.name"] = "alsa_output.usb-Generic_USB_Headset-00.analog-stereo",
  ["media.class"] = "Audio/Sink",
  ["device.id"] = "61",
  ["device.name"] = "alsa_card.usb-Generic_USB_Headset-00",
  ["device.bus"] = "usb",
}
HEADSET_MIC = {
  ["node.name"] = "alsa_input.usb-Generic_USB_Headset-00.mono-fallback",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "61",
  ["device.name"] = "alsa_card.usb-Generic_USB_Headset-00",
  ["priority.session"] = "1400",
}
AIRPODS_SINK = {
  ["node.name"] = "bluez_output.AA_BB_CC_DD_EE_FF.1",
  ["media.class"] = "Audio/Sink",
  ["device.id"] = "86",
  ["device.name"] = "bluez_card.AA_BB_CC_DD_EE_FF",
  ["device.bus"] = "bluetooth",
}
PODS_MIC = {
  ["node.name"] = "pods_input.airpods_pro",
  ["media.class"] = "Audio/Source",
  ["pods.device.id"] = "86",
  ["priority.session"] = "3100",
}
OTHER_PODS_MIC = {
  ["node.name"] = "pods_input.other_buds",
  ["media.class"] = "Audio/Source",
  ["pods.device.id"] = "99",
  ["priority.session"] = "3200",
}
HFP_MIC = {
  ["node.name"] = "bluez_input.AA_BB_CC_DD_EE_FF.0",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "86",
  ["device.name"] = "bluez_card.AA_BB_CC_DD_EE_FF",
  ["device.bus"] = "bluetooth",
  ["priority.session"] = "2010",
}
SCO_MIC = {
  ["node.name"] = "sco_internal.70",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "86",
  ["api.bluez5.internal"] = "true",
  ["priority.session"] = "2600",
}
HDMI_SINK = {
  ["node.name"] = "alsa_output.pci-0000_00_02.0.hdmi-stereo",
  ["media.class"] = "Audio/Sink",
  ["device.id"] = "70",
  ["device.name"] = "alsa_card.pci-0000_00_02.0",
}
USB_SPEAKERS_SINK = {
  ["node.name"] = "alsa_output.usb-Generic_USB_Speakers-00.analog-stereo",
  ["media.class"] = "Audio/Sink",
  ["device.id"] = "71",
  ["device.name"] = "alsa_card.usb-Generic_USB_Speakers-00",
}
"""

SCENARIOS = [
    (
        "hooks_ordered_for_default_node_selection",
        r"""
local finders = {
  "default-nodes/find-selected-default-node",
  "default-nodes/find-stored-default-node",
  "default-nodes/find-best-default-node",
}
local function list_has(value, want)
  if value == want then return true end
  if type(value) == "table" then
    for _, item in ipairs(value) do
      if item == want then return true end
    end
  end
  return false
end
local select_hooks = 0
for _, spec in ipairs(fake.hooks) do
  local is_select = false
  if type(spec.interests) == "table" then
    for _, interest in ipairs(spec.interests) do
      if fake.constraint_value(interest, "event.type") == "select-default-node" then
        is_select = true
      end
    end
  end
  if is_select then
    select_hooks = select_hooks + 1
    for _, finder in ipairs(finders) do
      check(list_has(spec.after, finder), "selection hook missing after " .. finder)
    end
    check(list_has(spec.before, "default-nodes/apply-default-node"),
          "selection hook missing before apply-default-node")
  end
end
check(select_hooks >= 1, "no selection hooks registered")
local sink_props = { ["event.type"] = "select-default-node", ["default-node.type"] = "audio.sink" }
local source_props = { ["event.type"] = "select-default-node", ["default-node.type"] = "audio.source" }
local manual_props = {
  ["event.type"] = "metadata-changed",
  ["metadata.name"] = "default",
  ["event.subject.key"] = "default.configured.audio.source",
}
local unmute_props = {
  ["event.type"] = "metadata-changed",
  ["metadata.name"] = "default",
  ["event.subject.key"] = "default.audio.source",
}
local found_sink, found_source, found_manual, found_unmute = false, false, false, false
for _, spec in ipairs(fake.hooks) do
  if fake.hook_matches(spec, sink_props) then found_sink = true end
  if fake.hook_matches(spec, source_props) then found_source = true end
  if fake.hook_matches(spec, manual_props) then found_manual = true end
  if fake.hook_matches(spec, unmute_props) then found_unmute = true end
end
check(found_sink, "no sink selection hook")
check(found_source, "no source selection hook")
check(found_manual, "no manual source metadata hook")
check(found_unmute, "no unmute metadata hook")
""",
        "",
        None,
    ),
    (
        "dock_selects_mono_fallback_over_monitor_analog_and_pods_priority",
        r"""
local available = {
  DOCK_SINK,
  DOCK_MONITOR,
  DOCK_ANALOG,
  DOCK_MIC,
  BUILTIN_MIC,
  PODS_MIC,
  HFP_MIC,
}
fake.select_sink(available, DOCK_SINK["node.name"])
local selected, priority = fake.select_source(available, PODS_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "dock microphone")
eq(priority, 40000, "override priority")
fake.assert_no_metadata_writes()
""",
        "",
        None,
    ),
    (
        "headset_selects_same_device_mic",
        r"""
local available = { HEADSET_SINK, HEADSET_MIC, BUILTIN_MIC, PODS_MIC, HFP_MIC }
fake.select_sink(available, HEADSET_SINK["node.name"])
local selected, priority = fake.select_source(available, PODS_MIC["node.name"])
eq(selected, HEADSET_MIC["node.name"], "headset microphone")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "builtin_speaker_selects_builtin_mic_over_pods_priority",
        r"""
local available = { BUILTIN_SPEAKER, BUILTIN_MIC, PODS_MIC, HFP_MIC, SCO_MIC }
fake.select_sink(available, BUILTIN_SPEAKER["node.name"])
fake.set_metadata("default.audio.source", PODS_MIC["node.name"])
local selected, priority = fake.select_source(available, PODS_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "builtin microphone")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "wired_device_name_match_without_device_id",
        r"""
local sink = shallow_copy(DOCK_SINK); sink["device.id"] = nil
local mic = shallow_copy(DOCK_MIC); mic["device.id"] = nil
local available = { sink, mic, BUILTIN_MIC }
fake.select_sink(available, sink["node.name"])
local selected, priority = fake.select_source(available, BUILTIN_MIC["node.name"])
eq(selected, mic["node.name"], "device name fallback")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "wired_numeric_string_device_id_match",
        r"""
local sink = shallow_copy(DOCK_SINK); sink["device.id"] = 51
local mic = shallow_copy(DOCK_MIC); mic["device.id"] = "51"
local available = { sink, mic, BUILTIN_MIC, PODS_MIC }
fake.select_sink(available, sink["node.name"])
local selected, priority = fake.select_source(available, PODS_MIC["node.name"])
eq(selected, mic["node.name"], "numeric/string wired id")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "wired_token_order_input_beats_mic",
        r"""
local mic_mic = {
  ["node.name"] = "dock.mic",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["priority.session"] = "900",
}
local mic_input = {
  ["node.name"] = "dock.input",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["priority.session"] = "100",
}
local available = { DOCK_SINK, mic_mic, mic_input, BUILTIN_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
local selected = fake.select_source(available, mic_mic["node.name"])
eq(selected, mic_input["node.name"], "input token wins over mic token")
""",
        "",
        None,
    ),
    (
        "wired_priority_session_breaks_token_tie",
        r"""
local low = {
  ["node.name"] = "dock.alpha.mono-fallback",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["priority.session"] = "10",
}
local high = {
  ["node.name"] = "dock.beta.mono-fallback",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["priority.session"] = "100",
}
local available = { DOCK_SINK, low, high }
fake.select_sink(available, DOCK_SINK["node.name"])
local selected = fake.select_source(available, high["node.name"])
eq(selected, high["node.name"], "session priority breaks token tie")
""",
        "",
        None,
    ),
    (
        "wired_custom_preferred_tokens_case_insensitive",
        r"""
local upper = shallow_copy(DOCK_ANALOG)
upper["node.name"] = "dock.ANALOG-stereo"
local available = { DOCK_SINK, DOCK_MIC, upper }
fake.select_sink(available, DOCK_SINK["node.name"])
local selected = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, upper["node.name"], "custom token preference, case-insensitive")
""",
        'package.loaded["audio-follow-policy"] = { preferred_source_tokens = { "AnAlOg" } }',
        None,
    ),
    (
        "airpods_selects_matching_pods_mic_never_hfp_or_other_pods",
        r"""
local available = { AIRPODS_SINK, BUILTIN_MIC, HFP_MIC, OTHER_PODS_MIC, PODS_MIC, SCO_MIC }
fake.select_sink(available, AIRPODS_SINK["node.name"])
fake.set_metadata("default.audio.source", BUILTIN_MIC["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, PODS_MIC["node.name"], "matching pods mic")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "airpods_numeric_sink_id_matches_string_pods_id",
        r"""
local sink = shallow_copy(AIRPODS_SINK); sink["device.id"] = 86
local available = { sink, BUILTIN_MIC, HFP_MIC, PODS_MIC }
fake.select_sink(available, sink["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, PODS_MIC["node.name"], "numeric sink id matches string pods id")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "airpods_string_sink_id_matches_numeric_pods_id",
        r"""
local pods = shallow_copy(PODS_MIC); pods["pods.device.id"] = 86
local available = { AIRPODS_SINK, BUILTIN_MIC, HFP_MIC, pods }
fake.select_sink(available, AIRPODS_SINK["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, pods["node.name"], "string sink id matches numeric pods id")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "airpods_rejects_wrong_device_pods",
        r"""
local available = { AIRPODS_SINK, BUILTIN_MIC, HFP_MIC, OTHER_PODS_MIC }
fake.select_sink(available, AIRPODS_SINK["node.name"])
fake.set_metadata("default.audio.source", BUILTIN_MIC["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "wrong-id pods ignored, keep safe")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "airpods_without_pods_never_selects_hfp_or_sco",
        r"""
local available = { AIRPODS_SINK, BUILTIN_MIC, HFP_MIC, SCO_MIC }
fake.select_sink(available, AIRPODS_SINK["node.name"])
fake.set_metadata("default.audio.source", HFP_MIC["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "safe mic instead of HFP/SCO")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "airpods_without_pods_keeps_safe_stock_pick",
        r"""
local available = { AIRPODS_SINK, BUILTIN_MIC, HFP_MIC }
fake.select_sink(available, AIRPODS_SINK["node.name"])
local selected, priority = fake.select_source(available, BUILTIN_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "safe stock pick stays")
eq(priority, 1000, "safe stock pick priority untouched")
""",
        "",
        None,
    ),
    (
        "bluetooth_mic_none_keeps_pods_out",
        r"""
local available = { AIRPODS_SINK, BUILTIN_MIC, PODS_MIC, HFP_MIC }
fake.select_sink(available, AIRPODS_SINK["node.name"])
fake.set_metadata("default.audio.source", BUILTIN_MIC["node.name"])
local selected, priority = fake.select_source(available, PODS_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "pods excluded when none")
eq(priority, 40000, "override priority")
""",
        'package.loaded["audio-follow-policy"] = { bluetooth_mic = "none" }',
        None,
    ),
    (
        "output_without_mic_replaces_unsafe_stock_pick",
        r"""
local available = { HDMI_SINK, PODS_MIC, HFP_MIC, SCO_MIC, DOCK_MONITOR, BUILTIN_MIC }
fake.select_sink(available, HDMI_SINK["node.name"])
for _, proposed in ipairs({ PODS_MIC["node.name"], HFP_MIC["node.name"], SCO_MIC["node.name"] }) do
  fake.set_metadata("default.audio.source", PODS_MIC["node.name"])
  local selected, priority = fake.select_source(available, proposed)
  eq(selected, BUILTIN_MIC["node.name"], "safe fallback for " .. proposed)
  eq(priority, 40000, "override priority for " .. proposed)
end
""",
        "",
        None,
    ),
    (
        "output_without_mic_keeps_safe_current_mic",
        r"""
local available = { HDMI_SINK, PODS_MIC, HEADSET_MIC, BUILTIN_MIC }
fake.select_sink(available, HDMI_SINK["node.name"])
fake.set_metadata("default.audio.source", HEADSET_MIC["node.name"])
local selected, priority = fake.select_source(available, PODS_MIC["node.name"])
eq(selected, HEADSET_MIC["node.name"], "keep current safe mic")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "output_without_mic_keeps_safe_stock_pick_untouched",
        r"""
local available = { HDMI_SINK, PODS_MIC, HEADSET_MIC, BUILTIN_MIC }
fake.select_sink(available, HDMI_SINK["node.name"])
local selected, priority = fake.select_source(available, HEADSET_MIC["node.name"])
eq(selected, HEADSET_MIC["node.name"], "safe stock pick stays")
eq(priority, 1000, "safe stock pick priority untouched")
fake.assert_no_metadata_writes()
""",
        "",
        None,
    ),
    (
        "unknown_sink_guards_against_hfp",
        r"""
fake.set_metadata("default.audio.sink", "alsa_output.gone")
fake.set_metadata("default.configured.audio.sink", "alsa_output.gone")
local available = { HFP_MIC, BUILTIN_MIC }
fake.set_metadata("default.audio.source", HFP_MIC["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "unknown sink picks safe mic")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "only_unsafe_mics_clears_default_source",
        r"""
local available = { AIRPODS_SINK, HFP_MIC, SCO_MIC }
fake.select_sink(available, AIRPODS_SINK["node.name"])
fake.set_metadata("default.audio.source", HFP_MIC["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, nil, "unsafe default cleared")
eq(priority, 40000, "clear priority")
""",
        "",
        None,
    ),
    (
        "no_sources_leaves_stock_untouched",
        r"""
local available = { HDMI_SINK }
fake.select_sink(available, HDMI_SINK["node.name"])
local selected, priority = fake.select_source(available, nil)
eq(selected, nil, "no source stays nil")
eq(priority, 1000, "no source priority untouched")
fake.assert_no_metadata_writes()
""",
        "",
        None,
    ),
    (
        "stale_bluez_configured_sink_keeps_current_safe_mic",
        r"""
fake.add_node(DOCK_SINK, nil)
fake.set_metadata("default.audio.sink", DOCK_SINK["node.name"])
fake.set_metadata("default.configured.audio.sink", AIRPODS_SINK["node.name"])
fake.set_metadata("default.audio.source", BUILTIN_MIC["node.name"])
local available = { DOCK_MIC, BUILTIN_MIC, PODS_MIC, HFP_MIC }
local selected, priority = fake.select_source(available, PODS_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "stale bluez guard keeps current")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "stale_bluez_configured_sink_replaces_unsafe_current_mic",
        r"""
fake.add_node(DOCK_SINK, nil)
fake.set_metadata("default.audio.sink", DOCK_SINK["node.name"])
fake.set_metadata("default.configured.audio.sink", AIRPODS_SINK["node.name"])
fake.set_metadata("default.audio.source", HFP_MIC["node.name"])
local available = { BUILTIN_MIC, HFP_MIC, PODS_MIC }
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "stale bluez guard picks best safe")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "stale_configured_source_cleared_so_repick_is_seen",
        r"""
local available = { DOCK_SINK, HDMI_SINK, DOCK_MIC, BUILTIN_MIC, PODS_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
fake.emit_metadata("default.configured.audio.source", BUILTIN_MIC["node.name"])
local selected, priority = fake.select_source(available, BUILTIN_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "manual pick holds")
eq(priority, 40000, "manual priority")
eq(#fake.metadata_writes, 0, "no clear for manual override")

fake.select_sink(available, HDMI_SINK["node.name"])
fake.select_sink(available, DOCK_SINK["node.name"])
selected, priority = fake.select_source(available, BUILTIN_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "new output follows dock")
eq(priority, 40000, "override priority")
eq(#fake.metadata_writes, 1, "stale configured source cleared once")
local w = fake.metadata_writes[1]
eq(w.subject, 0, "metadata subject")
eq(w.key, "default.configured.audio.source", "metadata key")
eq(w.kind, nil, "metadata kind")
eq(w.value, nil, "metadata value")
eq(fake.metadata["default.configured.audio.source"], nil, "configured source removed")

fake.emit_metadata("default.configured.audio.source", nil)
fake.emit_metadata("default.configured.audio.source", BUILTIN_MIC["node.name"])
selected, priority = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "re-pick after clear holds")
eq(priority, 40000, "re-pick priority")
eq(#fake.metadata_writes, 1, "still one metadata write")
""",
        "",
        None,
    ),
    (
        "configured_source_matching_choice_is_not_cleared",
        r"""
local available = { DOCK_SINK, DOCK_MIC, BUILTIN_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
fake.set_metadata("default.configured.audio.source", DOCK_MIC["node.name"])
local selected, priority = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "same-device mic")
eq(priority, 40000, "override priority")
fake.assert_no_metadata_writes()
""",
        "",
        None,
    ),
    (
        "manual_pick_holds_for_same_output_until_output_changes",
        r"""
local available = { DOCK_SINK, HEADSET_SINK, DOCK_MIC, HEADSET_MIC, BUILTIN_MIC, PODS_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
fake.emit_metadata("default.configured.audio.source", BUILTIN_MIC["node.name"])
local selected, priority = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "manual pick beats following")
eq(priority, 40000, "manual priority")

fake.select_sink(available, DOCK_SINK["node.name"])
selected = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "same sink reselect keeps manual")

fake.select_sink(available, HEADSET_SINK["node.name"])
selected, priority = fake.select_source(available, BUILTIN_MIC["node.name"])
eq(selected, HEADSET_MIC["node.name"], "output change clears manual")
eq(priority, 40000, "override priority")

fake.emit_metadata("default.configured.audio.source", BUILTIN_MIC["node.name"])
selected = fake.select_source(available, HEADSET_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "manual pick on headset holds")

fake.select_sink(available, DOCK_SINK["node.name"])
selected = fake.select_source(available, BUILTIN_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "dock switch clears headset manual")
""",
        "",
        None,
    ),
    (
        "boot_replay_manual_pick_before_first_sink_is_ignored",
        r"""
fake.add_node(DOCK_SINK, nil)
fake.set_metadata("default.audio.sink", DOCK_SINK["node.name"])
fake.set_metadata("default.configured.audio.sink", DOCK_SINK["node.name"])
local available = { DOCK_SINK, DOCK_MIC, BUILTIN_MIC, HFP_MIC }
fake.emit_metadata("default.configured.audio.source", HFP_MIC["node.name"])
local selected = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "boot replay pick is ignored")
""",
        "",
        None,
    ),
    (
        "cleared_configured_source_ends_manual_pick",
        r"""
local available = { DOCK_SINK, DOCK_MIC, BUILTIN_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
fake.emit_metadata("default.configured.audio.source", BUILTIN_MIC["node.name"])
local selected = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "manual pick holds first")

fake.emit_metadata("default.configured.audio.source", nil)
selected, priority = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "cleared pick returns to following")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "vanished_manual_mic_returns_to_following",
        r"""
local available = { DOCK_SINK, DOCK_MIC, BUILTIN_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
fake.emit_metadata("default.configured.audio.source", HEADSET_MIC["node.name"])
local selected = fake.select_source(available, BUILTIN_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "vanished manual mic ignored")
""",
        "",
        None,
    ),
    (
        "manual_pick_ignored_when_sticky_override_disabled",
        r"""
local available = { DOCK_SINK, DOCK_MIC, BUILTIN_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
fake.emit_metadata("default.configured.audio.source", BUILTIN_MIC["node.name"])
local selected, priority = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "sticky off ignores manual pick")
eq(priority, 40000, "override priority")
""",
        'package.loaded["audio-follow-policy"] = { sticky_manual_override = false }',
        None,
    ),
    (
        "follow_output_disabled_is_a_noop",
        r"""
local available = { AIRPODS_SINK, PODS_MIC, HFP_MIC, BUILTIN_MIC }
fake.select_sink(available, AIRPODS_SINK["node.name"])
fake.emit_metadata("default.configured.audio.source", BUILTIN_MIC["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, HFP_MIC["node.name"], "follow off leaves proposed selection")
eq(priority, 1000, "follow off leaves priority")
fake.assert_no_metadata_writes()
""",
        'package.loaded["audio-follow-policy"] = { follow_output = false }',
        None,
    ),
    (
        "missing_policy_module_uses_builtin_defaults",
        r"""
local available = { DOCK_SINK, DOCK_MONITOR, DOCK_ANALOG, DOCK_MIC, BUILTIN_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
local selected = fake.select_source(available, BUILTIN_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "defaults select dock mono-fallback")
""",
        "",
        "/nonexistent/?.lua",
    ),
    (
        "unmute_only_on_post_startup_switch_and_preserve_manual_mute",
        r"""
fake.add_node(BUILTIN_MIC, 31)
fake.add_node(DOCK_MIC, 32)
fake.set_volume(31, true, 0.4)
fake.set_volume(32, true, 0.7)

fake.emit_metadata("default.audio.source", BUILTIN_MIC["node.name"])
eq(fake.count_method("set-volume"), 0, "startup must not unmute")
eq(fake.volumes[31].mute, true, "startup mute stays")
eq(fake.volumes[31].volume, 0.4, "startup volume stays")

fake.emit_metadata("default.audio.source", DOCK_MIC["node.name"])
local sets = fake.calls_of("set-volume")
eq(#sets, 1, "one unmute on real switch")
eq(sets[1].id, 32, "switched node id")
eq(sets[1].arg.mute, false, "set mute false")
check(sets[1].arg.volume == nil or sets[1].arg.volume == 0.7, "volume not changed")
eq(fake.volumes[32].mute, false, "dock mic unmuted")
eq(fake.volumes[32].volume, 0.7, "dock volume preserved")

fake.volumes[32].mute = true
local before = fake.count_method("set-volume")
fake.emit_metadata("default.audio.source", DOCK_MIC["node.name"])
eq(fake.count_method("set-volume"), before, "repeat source must not unmute")
eq(fake.volumes[32].mute, true, "later manual mute stays")
""",
        "",
        None,
    ),
    (
        "mic_returning_after_all_sources_vanished_is_a_switch",
        r"""
fake.add_node(BUILTIN_MIC, 31)
fake.add_node(DOCK_MIC, 32)
fake.set_volume(31, true, 0.4)
fake.set_volume(32, true, 0.7)

fake.emit_metadata("default.audio.source", BUILTIN_MIC["node.name"])
eq(fake.count_method("set-volume"), 0, "startup no unmute")
fake.emit_metadata("default.audio.source", nil)
eq(fake.count_method("set-volume"), 0, "no source no unmute")
fake.emit_metadata("default.audio.source", DOCK_MIC["node.name"])
local sets = fake.calls_of("set-volume")
eq(#sets, 1, "mic after all vanished unmutes")
eq(sets[1].id, 32, "new mic id")
eq(fake.volumes[32].mute, false, "new mic unmuted")
""",
        "",
        None,
    ),
    (
        "no_mic_at_startup_does_not_end_startup",
        r"""
fake.add_node(BUILTIN_MIC, 31)
fake.set_volume(31, true, 0.4)
fake.emit_metadata("default.audio.source", nil)
fake.emit_metadata("default.audio.source", BUILTIN_MIC["node.name"])
eq(fake.count_method("set-volume"), 0, "first mic after startup is startup")
eq(fake.volumes[31].mute, true, "startup mute stays")
""",
        "",
        None,
    ),
    (
        "unmute_on_switch_disabled",
        r"""
fake.add_node(BUILTIN_MIC, 31)
fake.add_node(DOCK_MIC, 32)
fake.set_volume(31, true, 0.4)
fake.set_volume(32, true, 0.7)
fake.emit_metadata("default.audio.source", BUILTIN_MIC["node.name"])
fake.emit_metadata("default.audio.source", DOCK_MIC["node.name"])
eq(fake.count_method("set-volume"), 0, "unmute disabled")
eq(fake.volumes[32].mute, true, "mute untouched")
""",
        'package.loaded["audio-follow-policy"] = { unmute_on_switch = false }',
        None,
    ),
    (
        "already_unmuted_mic_gets_no_set_volume",
        r"""
fake.add_node(BUILTIN_MIC, 31)
fake.add_node(DOCK_MIC, 32)
fake.set_volume(31, false, 0.4)
fake.set_volume(32, false, 0.8)
fake.emit_metadata("default.audio.source", BUILTIN_MIC["node.name"])
fake.emit_metadata("default.audio.source", DOCK_MIC["node.name"])
eq(fake.count_method("set-volume"), 0, "already unmuted needs no set-volume")
eq(fake.volumes[32].volume, 0.8, "volume untouched")
""",
        "",
        None,
    ),
    (
        "capture_filter_excludes_sink_and_monitor_nodes",
        r"""
local sink_like = {
  ["node.name"] = "dock.mono-fallback.sink",
  ["media.class"] = "Audio/Sink",
  ["device.id"] = "51",
  ["priority.session"] = "9999",
}
local monitor_class = {
  ["node.name"] = "dock.mono-fallback.monitorclass",
  ["media.class"] = "Audio/Source",
  ["device.class"] = "monitor",
  ["device.id"] = "51",
  ["priority.session"] = "9998",
}
local monitor_suffix = {
  ["node.name"] = "dock.mono-fallback.monitor",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["priority.session"] = "9997",
}
local available = { DOCK_SINK, sink_like, monitor_class, monitor_suffix, DOCK_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
local selected, priority = fake.select_source(available, monitor_suffix["node.name"])
eq(selected, DOCK_MIC["node.name"], "only real microphone is eligible")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "wired_priority_driver_and_name_tie_breaks",
        r"""
local base_a = {
  ["node.name"] = "dock.alpha.mic",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["priority.session"] = "100",
  ["priority.driver"] = "50",
}
local base_b = {
  ["node.name"] = "dock.beta.mic",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["priority.session"] = "100",
  ["priority.driver"] = "50",
}
local base_c = {
  ["node.name"] = "dock.gamma.mic",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "51",
  ["priority.session"] = "100",
  ["priority.driver"] = "70",
}
local available = { DOCK_SINK, base_b, base_a, base_c }
fake.select_sink(available, DOCK_SINK["node.name"])
local selected = fake.select_source(available, base_b["node.name"])
eq(selected, base_c["node.name"], "driver priority breaks session and token tie")
local available2 = { DOCK_SINK, base_b, base_a }
fake.select_sink(available2, DOCK_SINK["node.name"])
selected = fake.select_source(available2, base_b["node.name"])
eq(selected, base_a["node.name"], "name ascending breaks complete tie")
""",
        "",
        None,
    ),
    (
        "safe_fallback_without_current_picks_highest_priority_safe_mic",
        r"""
local low_session = {
  ["node.name"] = "alsa_input.usb.low.mic",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "88",
  ["priority.session"] = "100",
  ["priority.driver"] = "999",
}
local alpha = {
  ["node.name"] = "alsa_input.usb.alpha.mic",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "89",
  ["priority.session"] = "300",
  ["priority.driver"] = "10",
}
local beta = {
  ["node.name"] = "alsa_input.usb.beta.mic",
  ["media.class"] = "Audio/Source",
  ["device.id"] = "90",
  ["priority.session"] = "300",
  ["priority.driver"] = "50",
}
local available = { HDMI_SINK, PODS_MIC, low_session, alpha, beta, HFP_MIC }
fake.select_sink(available, HDMI_SINK["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, beta["node.name"], "highest session then driver safe mic")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "stale_bluez_configured_sink_beats_manual_override",
        r"""
local available = { DOCK_SINK, DOCK_MIC, HEADSET_MIC, BUILTIN_MIC, PODS_MIC, HFP_MIC }
fake.add_node(DOCK_SINK, nil)
fake.select_sink(available, DOCK_SINK["node.name"])
fake.emit_metadata("default.configured.audio.source", HEADSET_MIC["node.name"])
fake.set_metadata("default.configured.audio.sink", AIRPODS_SINK["node.name"])
fake.set_metadata("default.audio.source", HFP_MIC["node.name"])
local selected, priority = fake.select_source(available, PODS_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "stale bluez guard beats manual pick")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "empty_configured_source_value_ends_manual_pick",
        r"""
local available = { DOCK_SINK, DOCK_MIC, BUILTIN_MIC }
fake.select_sink(available, DOCK_SINK["node.name"])
fake.emit_metadata("default.configured.audio.source", BUILTIN_MIC["node.name"])
local selected = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, BUILTIN_MIC["node.name"], "manual pick holds first")
fake.emit_metadata("default.configured.audio.source", "")
selected, priority = fake.select_source(available, DOCK_MIC["node.name"])
eq(selected, DOCK_MIC["node.name"], "empty configured pick returns to following")
eq(priority, 40000, "override priority")
""",
        "",
        None,
    ),
    (
        "clearing_unsafe_default_also_clears_configured_source",
        r"""
local available = { AIRPODS_SINK, HFP_MIC, SCO_MIC }
fake.select_sink(available, AIRPODS_SINK["node.name"])
fake.set_metadata("default.audio.source", HFP_MIC["node.name"])
fake.set_metadata("default.configured.audio.source", HFP_MIC["node.name"])
local selected, priority = fake.select_source(available, HFP_MIC["node.name"])
eq(selected, nil, "unsafe default cleared")
eq(priority, 40000, "clear priority")
eq(#fake.metadata_writes, 1, "stale configured source cleared")
eq(fake.metadata_writes[1].key, "default.configured.audio.source", "configured key")
eq(fake.metadata["default.configured.audio.source"], nil, "configured source removed")
""",
        "",
        None,
    ),
    (
        "unmute_skips_missing_node",
        r"""
fake.add_node(BUILTIN_MIC, 31)
fake.set_volume(31, false, 0.4)
fake.emit_metadata("default.audio.source", BUILTIN_MIC["node.name"])
fake.emit_metadata("default.audio.source", DOCK_MIC["node.name"])
eq(fake.count_method("set-volume"), 0, "missing switched node is ignored")
eq(fake.count_method("get-volume"), 0, "missing node is not queried")
""",
        "",
        None,
    ),
]


def check_conf(path: Path) -> list[str]:
    errors: list[str] = []
    if not path.is_file():
        return [f"missing config {path}"]
    text = path.read_text()
    if not text.strip():
        return [f"empty config {path}"]
    stripped = "\n".join(line.split("#", 1)[0] for line in text.splitlines())

    name_match = re.search(r"\bname\s*=\s*[\"']?audio-follow\.lua[\"']?", stripped)
    type_match = re.search(r"\btype\s*=\s*[\"']?script/lua[\"']?", stripped)
    if not name_match:
        errors.append("conf does not load component audio-follow.lua")
    if not type_match:
        errors.append("conf component is not type script/lua")

    requires_ok = False
    for block in re.findall(r"\brequires\s*=\s*\[([^\]]*)\]", stripped, flags=re.S):
        deps = set(re.findall(r"[A-Za-z0-9_.-]+", block))
        if "metadata.default" in deps and "api.mixer" in deps:
            requires_ok = True
            break
    if not requires_ok:
        errors.append("conf component must require both metadata.default and api.mixer")

    provides_match = re.search(r"\bprovides\s*=\s*([A-Za-z0-9_.-]+)", stripped)
    if not provides_match:
        errors.append("conf component has no provides hook group")
    else:
        provides = provides_match.group(1)
        if not provides.startswith("hooks.default-nodes."):
            errors.append(f"conf provides unexpected hook group {provides}")
        required_pattern = re.escape(provides) + r"\s*=\s*[\"']?required[\"']?"
        if not re.search(required_pattern, stripped):
            errors.append(f"conf main profile does not mark {provides} as required")
    if not re.search(r"\bwireplumber\.profiles\s*=", stripped):
        errors.append("conf has no wireplumber.profiles section")
    return errors


def run_scenario(
    name: str,
    body: str,
    policy_preload: str,
    package_path_override: str | None,
    script_text: str,
    lua: str,
) -> str | None:
    if package_path_override is not None:
        package_path = package_path_override
    else:
        package_path = f"{LIB_DIR}/?.lua;{SCRIPT.parent}/?.lua"

    code = "\n".join(
        [
            PRELUDE,
            f"package.path = {lua_string(package_path)}",
            policy_preload,
            "io = nil",
            "loadfile = nil",
            "dofile = nil",
            "loadstring = nil",
            "os.execute = nil",
            "_G = nil",
            "local _ok, _err = pcall(function()",
            script_text,
            "end)",
            'if not _ok then error("script load/execute error: " .. tostring(_err), 0) end',
            body,
            'print("OK")',
        ]
    )
    try:
        proc = subprocess.run(
            [lua, "-"],
            input=code,
            text=True,
            capture_output=True,
            timeout=10,
        )
    except subprocess.TimeoutExpired:
        return "timed out"
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        return detail or f"lua exited {proc.returncode}"
    if "OK" not in proc.stdout.splitlines():
        return f"missing OK marker; stdout={proc.stdout!r}"
    return None


def main() -> None:
    failures: list[str] = []

    if not SCRIPT.is_file():
        failures.append(f"missing policy script {SCRIPT}")
        script_text = ""
    else:
        script_text = SCRIPT.read_text()
        if not script_text.strip():
            failures.append(f"empty policy script {SCRIPT}")

    failures.extend(check_conf(CONF))

    lua = lua_bin()
    if not script_text.strip():
        for failure in failures:
            print(f"FAIL: {failure}", file=sys.stderr)
        sys.exit(1)

    for name, body, preload, package_override in SCENARIOS:
        error = run_scenario(name, body, preload, package_override, script_text, lua)
        if error is not None:
            failures.append(f"{name}: {error.splitlines()[0]}")

    if failures:
        for failure in failures:
            print(f"FAIL: {failure}", file=sys.stderr)
        print(f"{len(failures)} check(s) failed", file=sys.stderr)
        sys.exit(1)

    print(f"{len(SCENARIOS)} Lua behavior checks and config checks passed")


if __name__ == "__main__":
    main()
