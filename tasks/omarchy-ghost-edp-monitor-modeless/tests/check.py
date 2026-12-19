import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

APP_ROOT = Path(os.environ.get("OMARCHY_TEST_APP_ROOT") or "/app")
MODELESS = APP_ROOT / "bin" / "omarchy-hyprland-monitor-modeless"
WORKSPACES = APP_ROOT / "default" / "hypr" / "monitor-workspaces.lua"


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def check_modeless():
    require(MODELESS.is_file(), f"missing artifact: {MODELESS}")
    require(os.access(MODELESS, os.X_OK), f"artifact is not executable: {MODELESS}")

    ghost = {
        "name": "eDP-2",
        "width": 0,
        "height": 0,
        "disabled": False,
        "availableModes": [],
        "description": "",
        "make": "",
        "model": "",
    }
    real_edp = {
        "name": "eDP-1",
        "width": 3072,
        "height": 1920,
        "disabled": False,
        "availableModes": ["3072x1920@60.00Hz"],
        "description": "Apple Computer Inc Color LCD",
        "make": "Apple Computer Inc",
        "model": "Color LCD",
    }
    disabled_real_edp = {
        "name": "eDP-1",
        "width": 0,
        "height": 0,
        "disabled": True,
        "availableModes": ["3072x1920@60.00Hz"],
        "description": "Apple Computer Inc Color LCD",
        "make": "Apple Computer Inc",
        "model": "Color LCD",
    }
    dp4 = {
        "name": "DP-4",
        "width": 1920,
        "height": 1080,
        "disabled": False,
        "availableModes": ["1920x1080@60.00Hz"],
        "description": "Lenovo S27e-20",
        "make": "Lenovo",
        "model": "S27e-20",
    }

    def zero_panel(name="eDP-2", **fields):
        panel = {
            "name": name,
            "width": 0,
            "height": 0,
            "disabled": False,
            "availableModes": [],
            "description": "",
            "make": "",
            "model": "",
        }
        panel.update(fields)
        return panel

    cases = [
        ("ghost eDP-2 beside enabled real eDP-1 is not modeless", [ghost, real_edp], 1, False),
        ("ghost eDP-2 beside disabled real eDP-1 in clamshell is not modeless", [ghost, disabled_real_edp], 1, False),
        (
            "ghost eDP-2 beside disabled real eDP-1 and external DP-4 is not modeless",
            [ghost, disabled_real_edp, dp4],
            1,
            False,
        ),
        ("lone 0x0 internal panel is still modeless", [ghost], 0, False),
        (
            "lone 0x0 internal panel with missing metadata is still modeless",
            [{"name": "eDP-1", "width": 0, "height": 0, "disabled": False}],
            0,
            False,
        ),
        ("ghost eDP-2 with only an external DP-4 is still modeless", [ghost, dp4], 0, False),
        (
            "ghost with absent modes and identity fields is suppressed beside real eDP-1",
            [{"name": "eDP-2", "width": 0, "height": 0, "disabled": False}, real_edp],
            1,
            False,
        ),
        (
            "0x0 internal panel advertising a mode is real",
            [zero_panel(availableModes=["3072x1920@60.00Hz"]), real_edp],
            0,
            False,
        ),
        (
            "0x0 internal panel with a description is real",
            [zero_panel(description="Some panel"), real_edp],
            0,
            False,
        ),
        (
            "0x0 internal panel with a make is real",
            [zero_panel(make="Apple Computer Inc"), real_edp],
            0,
            False,
        ),
        (
            "0x0 internal panel with a model is real",
            [zero_panel(model="Color LCD"), real_edp],
            0,
            False,
        ),
        (
            "0x0 identityless external connector is still modeless",
            [zero_panel("DP-2"), real_edp],
            0,
            False,
        ),
        ("healthy dual monitor setup is not modeless", [real_edp, dp4], 1, False),
        ("healthy single internal panel is not modeless", [real_edp], 1, False),
        ("healthy single external monitor is not modeless", [dp4], 1, False),
        (
            "external modeless monitor among working monitors is detected",
            [real_edp, {"name": "DP-2", "width": 0, "height": 0, "disabled": False}],
            0,
            False,
        ),
        (
            "disabled monitor is not reported as modeless",
            [{"name": "DP-1", "width": 0, "height": 0, "disabled": True}],
            1,
            False,
        ),
        ("disabled ghost internal connector is not modeless", [dict(ghost, disabled=True), real_edp], 1, False),
        (
            "modeless mirrored external monitor is detected",
            [real_edp, {"name": "HDMI-A-1", "width": 0, "height": 0, "disabled": False, "mirrorOf": "eDP-1"}],
            0,
            False,
        ),
        ("empty monitor list is not modeless", [], 1, False),
        ("LVDS ghost beside a real LVDS panel is not modeless", [
            zero_panel("LVDS-2"),
            {
                "name": "LVDS-1",
                "width": 1366,
                "height": 768,
                "disabled": False,
                "availableModes": ["1366x768@60.00Hz"],
                "description": "Panel",
                "make": "Maker",
                "model": "Panel",
            },
        ], 1, False),
        ("DSI ghost beside a real DSI panel is not modeless", [
            zero_panel("DSI-2"),
            {
                "name": "DSI-1",
                "width": 1920,
                "height": 1200,
                "disabled": False,
                "availableModes": ["1920x1200@60.00Hz"],
                "description": "Panel",
                "make": "Maker",
                "model": "Panel",
            },
        ], 1, False),
        ("unreadable monitor JSON cannot say", "not json", 2, False),
        ("unreachable compositor cannot say", [ghost], 2, True),
    ]

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        fake_hyprctl = bin_dir / "hyprctl"
        fake_hyprctl.write_text(
            """#!/bin/bash
if [[ ${1:-} == "monitors" && ${2:-} == "all" && ${3:-} == "-j" ]]; then
  if [[ -n ${FAKE_HYPRCTL_FAIL:-} ]]; then
    exit 4
  fi
  cat "$FAKE_MONITORS_FILE"
  exit 0
fi
exit 1
"""
        )
        fake_hyprctl.chmod(0o755)
        monitors_file = tmp_path / "monitors.json"

        base_env = os.environ.copy()
        base_env["PATH"] = f"{bin_dir}:{base_env.get('PATH', '/usr/bin:/bin')}"
        base_env["FAKE_MONITORS_FILE"] = str(monitors_file)

        for name, payload, expected, fail_hyprctl in cases:
            if isinstance(payload, str):
                monitors_file.write_text(payload)
            else:
                monitors_file.write_text(json.dumps(payload))
            env = base_env.copy()
            if fail_hyprctl:
                env["FAKE_HYPRCTL_FAIL"] = "1"
            else:
                env.pop("FAKE_HYPRCTL_FAIL", None)
            proc = subprocess.run([str(MODELESS)], env=env, capture_output=True, text=True, timeout=15)
            require(
                proc.returncode == expected,
                f"modeless: {name}: expected exit {expected}, got {proc.returncode} "
                f"(stdout={proc.stdout!r}, stderr={proc.stderr!r})",
            )
            print(f"PASS modeless: {name}")


LUA_PRELUDE = r"""
local app_root = os.getenv("OMARCHY_APP_ROOT") or "/app"
package.path = app_root .. "/?.lua;" .. app_root .. "/?/init.lua;" .. package.path

world = { monitors = {}, workspaces = {}, windows = {}, neighbours = {}, focused = nil, active_window = nil, swaps = 0, handlers = {}, timers = {}, calls = 0 }

o = {
  bind_expressions = {},
  shell_quote = function(value) return "'" .. value .. "'" end,
}

local monitor_object, workspace_object

function monitor_named(name)
  for _, monitor in ipairs(world.monitors) do
    if monitor.name == name then return monitor end
  end
end

local function workspace_numbered(id)
  for _, workspace in ipairs(world.workspaces) do
    if workspace.id == id then return workspace end
  end
end

local function create(id, monitor)
  local workspace = { id = id, monitor = monitor }
  world.workspaces[#world.workspaces + 1] = workspace
  return workspace
end

local function activate(workspace)
  local monitor = monitor_named(workspace.monitor)
  assert(monitor, "Workspace has no monitor")
  monitor.active = workspace.id
end

local function windows_on(id)
  local count = 0
  for _, window in pairs(world.windows) do
    if window.workspace == id then count = count + 1 end
  end
  return count
end

local function cleanup()
  local kept = {}
  for _, workspace in ipairs(world.workspaces) do
    local monitor = monitor_named(workspace.monitor)
    if windows_on(workspace.id) > 0 or (monitor and monitor.active == workspace.id) then
      kept[#kept + 1] = workspace
    end
  end
  world.workspaces = kept
end

local function lowest_free()
  local id = 1
  while workspace_numbered(id) do id = id + 1 end
  return id
end

local function move_workspace(workspace, target)
  local old = monitor_named(workspace.monitor)
  if old and old.active == workspace.id then
    local fallback
    for _, other in ipairs(world.workspaces) do
      if other.monitor == old.name and other.id ~= workspace.id then fallback = other break end
    end
    fallback = fallback or create(lowest_free(), old.name)
    old.active = fallback.id
    if world.focused == old.name then
      target.active = workspace.id
      world.focused = target.name
    end
  end
  workspace.monitor = target.name
end

function workspace_object(workspace)
  if not workspace then return nil end
  return setmetatable({}, { __index = function(_, key)
    if key == "id" then return workspace.id end
    if key == "name" then return tostring(workspace.id) end
    if key == "special" then return false end
    if key == "windows" then return windows_on(workspace.id) end
    if key == "monitor" then return monitor_object(monitor_named(workspace.monitor)) end
  end })
end

function monitor_object(monitor)
  if not monitor then return nil end
  return setmetatable({
    set_workspace = function(_, spec)
      world.calls = world.calls + 1
      local workspace = workspace_numbered(tonumber(spec.workspace))
      if workspace and workspace.monitor == monitor.name then
        monitor.active = workspace.id
        world.focused = monitor.name
      end
    end,
  }, { __index = function(_, key)
    if key == "focused" then return world.focused == monitor.name end
    if key == "active_workspace" then return workspace_object(workspace_numbered(monitor.active)) end
    if key == "is_mirror" then return monitor.is_mirror == true end
    return monitor[key]
  end })
end

local function resolve(id)
  local workspace = workspace_numbered(id)
  return workspace or create(id, world.focused)
end

hl = {
  on = function(name, handler) world.handlers[name] = handler end,
  dispatch = function(dispatcher)
    world.calls = world.calls + 1
    return dispatcher()
  end,
  timer = function(callback) world.timers[#world.timers + 1] = callback end,
  get_monitors = function()
    local list = {}
    for _, monitor in ipairs(world.monitors) do list[#list + 1] = monitor_object(monitor) end
    table.sort(list, function(left, right) return left.id < right.id end)
    return list
  end,
  get_monitor = function(selector)
    local neighbours = world.neighbours[world.focused] or {}
    if selector:match("^[lrud]$") then return monitor_object(monitor_named(neighbours[selector])) end
    return monitor_object(monitor_named(selector))
  end,
  get_active_monitor = function() return monitor_object(monitor_named(world.focused)) end,
  get_active_workspace = function() return workspace_object(workspace_numbered(monitor_named(world.focused).active)) end,
  get_workspace = function(id) return workspace_object(workspace_numbered(tonumber(id))) end,
  get_workspaces = function()
    local list = {}
    for _, workspace in ipairs(world.workspaces) do list[#list + 1] = workspace_object(workspace) end
    return list
  end,
  get_active_window = function()
    return world.active_window and { address = world.active_window } or nil
  end,
  get_window = function(selector)
    local address = selector:match("^address:(.+)$")
    return world.windows[address] and { address = address } or nil
  end,
  dsp = {
    focus = function(spec)
      return function()
        if spec.monitor then
          world.focused = spec.monitor
        elseif spec.window then
          local window = world.windows[spec.window:match("^address:(.+)$")]
          world.active_window = spec.window:match("^address:(.+)$")
          world.focused = workspace_numbered(window.workspace).monitor
        elseif spec.workspace then
          local workspace = resolve(tonumber(spec.workspace))
          if spec.on_current_monitor and workspace.monitor ~= world.focused then
            local away = monitor_named(workspace.monitor)
            if away.active == workspace.id then
              world.swaps = world.swaps + 1
              away.active, monitor_named(world.focused).active = monitor_named(world.focused).active, away.active
              workspace_numbered(away.active).monitor = away.name
            end
            workspace.monitor = world.focused
          end
          activate(workspace)
          world.focused = workspace.monitor
        end
        cleanup()
      end
    end,
    workspace = {
      move = function(spec)
        return function()
          local target = monitor_named(spec.monitor)
          if not target then error("Monitor not found") end
          local id = spec.workspace and tonumber(spec.workspace) or monitor_named(world.focused).active
          move_workspace(workspace_numbered(id), target)
          cleanup()
        end
      end,
      change_id = function(spec)
        return function()
          local workspace = workspace_numbered(tonumber(spec.workspace))
          local old = workspace.id
          workspace.id = spec.id
          for _, monitor in ipairs(world.monitors) do
            if monitor.active == old then monitor.active = spec.id end
          end
          for _, window in pairs(world.windows) do
            if window.workspace == old then window.workspace = spec.id end
          end
        end
      end,
    },
    window = {
      move = function(spec)
        return function()
          if spec.monitor then
            local target = monitor_named(spec.monitor)
            if not target then error("Invalid monitor / monitor doesn't exist") end
            world.windows[world.active_window].workspace = target.active
            world.focused = target.name
            cleanup()
            return
          end
          local workspace = resolve(tonumber(spec.workspace))
          world.windows[spec.window:match("^address:(.+)$")].workspace = workspace.id
          if spec.follow then
            activate(workspace)
            world.focused = workspace.monitor
          end
          cleanup()
        end
      end,
    },
  },
}

function fire_timers()
  local timers = world.timers
  world.timers = {}
  for _, callback in ipairs(timers) do callback() end
end

function load_module()
  package.loaded["default.hypr.monitor-workspaces"] = nil
  return require("default.hypr.monitor-workspaces")
end

function add_monitor(spec)
  world.monitors[#world.monitors + 1] = spec
  if spec.active and not workspace_numbered(spec.active) then
    create(spec.active, spec.name)
  end
end

function add_workspace(id, monitor_name)
  if not workspace_numbered(id) then
    create(id, monitor_name)
  end
end

function state_file()
  local file = io.open(os.getenv("XDG_STATE_HOME") .. "/omarchy/monitors/workspaces")
  local content = file and file:read("a") or ""
  if file then file:close() end
  return content
end

function check(condition, message)
  assert(condition, message)
end
"""


def check_workspaces():
    require(WORKSPACES.is_file(), f"missing artifact: {WORKSPACES}")
    lua = shutil.which("lua5.4") or shutil.which("lua")
    require(lua is not None, "missing lua5.4 interpreter")

    scenarios = [
        (
            "ghost eDP-2 beside real eDP-1 and external DP-4 gets no identity or block",
            """
add_monitor({ name = "eDP-2", id = 0, description = "", width = 0, height = 0, available_modes = {}, active = 1 })
add_monitor({ name = "DP-4", id = 1, description = "Lenovo S27e-20", width = 1920, height = 1080, available_modes = { { width = 1920, height = 1080, refresh_rate = 60 } }, active = 2 })
add_monitor({ name = "eDP-1", id = 3, description = "Apple Computer Inc Color LCD", width = 3072, height = 1920, available_modes = { { width = 3072, height = 1920, refresh_rate = 60 } }, active = 3 })
add_workspace(1, "eDP-2")
add_workspace(2, "DP-4")
add_workspace(3, "eDP-1")
world.focused = "DP-4"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-2"] == nil, "ghost eDP-2 must not get an identity")
check(ids["eDP-1"] == "Apple Computer Inc Color LCD", "real eDP-1 must keep its identity")
check(ids["DP-4"] == "Lenovo S27e-20", "external DP-4 must keep its identity")
check(m.workspace_id(hl.get_monitor("eDP-1"), 1) == 1, "real eDP-1 owns block 0")
check(m.workspace_id(hl.get_monitor("DP-4"), 1) == 11, "external DP-4 owns block 1")
local state = state_file()
check(state:find("eDP-2", 1, true) == nil, "ghost eDP-2 must not appear in state: " .. state)
check(state:find("\\teDP-1\\t", 1, true) ~= nil, "real eDP-1 must appear in state: " .. state)
check(state:find("\\tDP-4\\t", 1, true) ~= nil, "external DP-4 must appear in state: " .. state)
""",
        ),
        (
            "ghost beside disabled real panel in clamshell is suppressed",
            """
add_monitor({ name = "eDP-2", id = 0, description = "", width = 0, height = 0, available_modes = {}, active = 1 })
add_monitor({ name = "eDP-1", id = 1, description = "Apple Computer Inc Color LCD", width = 0, height = 0, disabled = true, available_modes = { { width = 3072, height = 1920, refresh_rate = 60 } }, active = 2 })
add_workspace(1, "eDP-2")
add_workspace(2, "eDP-1")
world.focused = "eDP-1"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-2"] == nil, "ghost must be excluded beside a disabled real panel")
check(ids["eDP-1"] == "Apple Computer Inc Color LCD", "disabled real panel keeps its identity")
local state = state_file()
check(state:find("eDP-2", 1, true) == nil, "ghost must not appear in state: " .. state)
check(state:find("\\teDP-1\\t", 1, true) ~= nil, "disabled real panel keeps its block: " .. state)
check(m.workspace_id(hl.get_monitor("eDP-1"), 1) == 1, "disabled real panel owns block 0")
""",
        ),
        (
            "real 0x0 panel advertising a mode keeps identity and block",
            """
add_monitor({ name = "eDP-2", id = 0, description = "", width = 0, height = 0, available_modes = { { width = 3072, height = 1920, refresh_rate = 60 } }, active = 1 })
add_monitor({ name = "DP-4", id = 1, description = "Lenovo S27e-20", width = 1920, height = 1080, available_modes = { { width = 1920, height = 1080, refresh_rate = 60 } }, active = 2 })
add_workspace(1, "eDP-2")
add_workspace(2, "DP-4")
world.focused = "DP-4"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-2"] == "eDP-2", "0x0 panel advertising a mode keeps its identity")
check(ids["DP-4"] == "Lenovo S27e-20", "external monitor keeps its identity")
local state = state_file()
check(state:find("\\teDP-2\\t", 1, true) ~= nil, "0x0 panel advertising a mode keeps a block: " .. state)
check(m.workspace_id(hl.get_monitor("eDP-2"), 1) == 1, "real 0x0 panel owns block 0")
check(m.workspace_id(hl.get_monitor("DP-4"), 1) == 11, "external monitor owns block 1")
""",
        ),
        (
            "missing available_modes is not an empty mode list in Lua",
            """
add_monitor({ name = "eDP-2", id = 0, description = "", width = 0, height = 0, active = 1 })
add_monitor({ name = "eDP-1", id = 1, description = "Panel", width = 3072, height = 1920, available_modes = { { width = 3072, height = 1920, refresh_rate = 60 } }, active = 2 })
add_workspace(1, "eDP-2")
add_workspace(2, "eDP-1")
world.focused = "eDP-1"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-2"] == "eDP-2", "a panel with missing available_modes must not be treated as a ghost")
check(ids["eDP-1"] == "Panel", "real panel keeps its identity")
local state = state_file()
check(state:find("\\teDP-2\\t", 1, true) ~= nil, "panel with nil modes keeps a block: " .. state)
check(m.workspace_id(hl.get_monitor("eDP-2"), 1) == 1, "panel with nil modes owns block 0")
check(m.workspace_id(hl.get_monitor("eDP-1"), 1) == 11, "real eDP-1 owns block 1")
""",
        ),
        (
            "lone ghost internal connector is kept when no real monitor exists",
            """
add_monitor({ name = "eDP-2", id = 0, description = "", width = 0, height = 0, available_modes = {}, active = 1 })
add_workspace(1, "eDP-2")
world.focused = "eDP-2"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-2"] == "eDP-2", "lone ghost must remain when no real monitor exists")
local state = state_file()
check(state:find("\\teDP-2\\t", 1, true) ~= nil, "lone ghost keeps a block: " .. state)
""",
        ),
        (
            "mirror monitor does not count as real",
            """
add_monitor({ name = "eDP-2", id = 0, description = "", width = 0, height = 0, available_modes = {}, active = 1 })
add_monitor({ name = "DP-1", id = 1, description = "Lenovo S27e-20", width = 1920, height = 1080, is_mirror = true, available_modes = { { width = 1920, height = 1080, refresh_rate = 60 } }, active = 2 })
add_workspace(1, "eDP-2")
add_workspace(2, "DP-1")
world.focused = "DP-1"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-2"] == "eDP-2", "a mirror must not make the lone ghost look covered by a real monitor")
check(ids["DP-1"] == nil, "mirror must be excluded from workspace identities")
local state = state_file()
check(state:find("DP-1", 1, true) == nil, "mirror must not appear in state: " .. state)
""",
        ),
        (
            "normal multi-monitor setup excludes mirror and ghost but keeps real blocks",
            """
add_monitor({ name = "eDP-1", id = 0, description = "Panel", width = 3072, height = 1920, active = 1 })
add_monitor({ name = "DP-1", id = 1, description = "LG", width = 1920, height = 1080, active = 11 })
add_monitor({ name = "DP-2", id = 2, description = "LG", width = 1920, height = 1080, is_mirror = true, active = 12 })
add_monitor({ name = "eDP-2", id = 3, description = "", width = 0, height = 0, available_modes = {}, active = 13 })
add_workspace(1, "eDP-1")
add_workspace(11, "DP-1")
add_workspace(12, "DP-2")
add_workspace(13, "eDP-2")
world.focused = "DP-1"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-1"] == "Panel", "eDP-1 keeps its identity")
check(ids["DP-1"] == "LG", "DP-1 keeps its identity")
check(ids["DP-2"] == nil, "mirror DP-2 has no identity")
check(ids["eDP-2"] == nil, "ghost eDP-2 has no identity")
check(m.workspace_id(hl.get_monitor("eDP-1"), 1) == 1, "eDP-1 owns block 0")
check(m.workspace_id(hl.get_monitor("DP-1"), 1) == 11, "DP-1 owns block 1")
local state = state_file()
check(state:find("eDP-2", 1, true) == nil, "ghost eDP-2 not in state: " .. state)
check(state:find("DP-2", 1, true) == nil, "mirror DP-2 not in state: " .. state)
check(state:find("\\teDP-1\\t", 1, true) ~= nil and state:find("\\tDP-1\\t", 1, true) ~= nil, "real monitors in state: " .. state)
""",
        ),
        (
            "gone monitor does not count as real",
            """
add_monitor({ name = "eDP-2", id = 0, description = "", width = 0, height = 0, available_modes = {}, active = 1 })
add_monitor({ name = "eDP-1", id = 1, description = "Apple Computer Inc Color LCD", width = 3072, height = 1920, available_modes = { { width = 3072, height = 1920, refresh_rate = 60 } }, active = 2 })
add_workspace(1, "eDP-2")
add_workspace(2, "eDP-1")
world.focused = "eDP-1"
local m = load_module()
m.reconcile(nil, "eDP-1")
local state = state_file()
check(state:find("\\teDP-2\\t", 1, true) ~= nil, "a gone real monitor must not make the ghost look covered: " .. state)
""",
        ),
        (
            "0x0 panel with a description is not a ghost in Lua",
            """
add_monitor({ name = "eDP-2", id = 0, description = "Some panel", width = 0, height = 0, available_modes = {}, active = 1 })
add_monitor({ name = "DP-4", id = 1, description = "Lenovo S27e-20", width = 1920, height = 1080, active = 2 })
add_workspace(1, "eDP-2")
add_workspace(2, "DP-4")
world.focused = "DP-4"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-2"] == "Some panel", "0x0 panel with a description keeps its identity")
check(ids["DP-4"] == "Lenovo S27e-20", "external monitor keeps its identity")
local state = state_file()
check(state:find("\\teDP-2\\t", 1, true) ~= nil, "0x0 panel with a description keeps a block: " .. state)
""",
        ),
        (
            "missing description counts as empty for a ghost alongside a real panel",
            """
add_monitor({ name = "eDP-2", id = 0, width = 0, height = 0, available_modes = {}, active = 1 })
add_monitor({ name = "eDP-1", id = 1, description = "Panel", width = 3072, height = 1920, available_modes = { { width = 3072, height = 1920, refresh_rate = 60 } }, active = 2 })
add_workspace(1, "eDP-2")
add_workspace(2, "eDP-1")
world.focused = "eDP-1"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-2"] == nil, "ghost with nil description must be excluded")
check(ids["eDP-1"] == "Panel", "real eDP-1 keeps its identity")
local state = state_file()
check(state:find("eDP-2", 1, true) == nil, "ghost must not appear in state: " .. state)
""",
        ),
        (
            "LVDS and DSI ghost connectors are also excluded",
            """
add_monitor({ name = "eDP-1", id = 0, description = "Panel", width = 2560, height = 1440, active = 1 })
add_monitor({ name = "eDP-2", id = 1, description = "", width = 0, height = 0, available_modes = {}, active = 2 })
add_monitor({ name = "LVDS-2", id = 2, description = "", width = 0, height = 0, available_modes = {}, active = 3 })
add_monitor({ name = "DSI-2", id = 3, description = "", width = 0, height = 0, available_modes = {}, active = 4 })
add_workspace(1, "eDP-1")
add_workspace(2, "eDP-2")
add_workspace(3, "LVDS-2")
add_workspace(4, "DSI-2")
world.focused = "eDP-1"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-1"] == "Panel", "real eDP-1 keeps its identity")
check(ids["eDP-2"] == nil and ids["LVDS-2"] == nil and ids["DSI-2"] == nil, "all internal ghost types are excluded")
local state = state_file()
check(state:find("eDP-2", 1, true) == nil and state:find("LVDS-2", 1, true) == nil and state:find("DSI-2", 1, true) == nil, "ghosts absent from state: " .. state)
""",
        ),
        (
            "ghost beside an external monitor only is excluded by Lua workspaces",
            """
add_monitor({ name = "eDP-2", id = 0, description = "", width = 0, height = 0, available_modes = {}, active = 1 })
add_monitor({ name = "DP-4", id = 1, description = "Lenovo S27e-20", width = 1920, height = 1080, active = 2 })
add_workspace(1, "eDP-2")
add_workspace(2, "DP-4")
world.focused = "DP-4"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["eDP-2"] == nil, "ghost is excluded when any real monitor exists")
check(ids["DP-4"] == "Lenovo S27e-20", "external monitor keeps its identity")
check(m.workspace_id(hl.get_monitor("DP-4"), 1) == 1, "external monitor owns block 0")
local state = state_file()
check(state:find("eDP-2", 1, true) == nil, "ghost must not appear in state: " .. state)
""",
        ),
        (
            "healthy single monitor keeps its block",
            """
add_monitor({ name = "DP-1", id = 0, description = "Dell", width = 2560, height = 1440, active = 1 })
add_workspace(1, "DP-1")
world.focused = "DP-1"
local m = load_module()
world.handlers["hyprland.start"]()
local ids = m.identities()
check(ids["DP-1"] == "Dell", "single monitor keeps its identity")
check(m.workspace_id(hl.get_monitor("DP-1"), 1) == 1, "single monitor owns block 0")
local state = state_file()
check(state:find("0\\tDP-1\\tDell", 1, true) ~= nil, "single monitor saved: " .. state)
""",
        ),
        (
            "healthy three-monitor setup keeps blocks 1, 11 and 21",
            """
add_monitor({ name = "eDP-1", id = 0, description = "Panel", width = 3072, height = 1920, active = 1 })
add_monitor({ name = "DP-1", id = 1, description = "LG", width = 1920, height = 1080, active = 11 })
add_monitor({ name = "DP-2", id = 2, description = "XENEON", width = 2560, height = 1440, active = 21 })
add_workspace(1, "eDP-1")
add_workspace(11, "DP-1")
add_workspace(21, "DP-2")
world.focused = "DP-1"
local m = load_module()
world.handlers["hyprland.start"]()
check(m.workspace_id(hl.get_monitor("eDP-1"), 1) == 1, "laptop panel owns block 0")
check(m.workspace_id(hl.get_monitor("DP-1"), 1) == 11, "next monitor owns block 1")
check(m.workspace_id(hl.get_monitor("DP-2"), 1) == 21, "third monitor owns block 2")
local state = state_file()
check(state:find("0\\teDP-1\\tPanel", 1, true) ~= nil, "eDP-1 saved")
check(state:find("1\\tDP-1\\tLG", 1, true) ~= nil, "DP-1 saved")
check(state:find("2\\tDP-2\\tXENEON", 1, true) ~= nil, "DP-2 saved")
""",
        ),
    ]

    for name, code in scenarios:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            state_dir = tmp_path / "state"
            (state_dir / "omarchy" / "monitors").mkdir(parents=True)
            script = tmp_path / "scenario.lua"
            script.write_text(LUA_PRELUDE + "\n" + code)
            env = os.environ.copy()
            env["HOME"] = str(tmp_path)
            env["XDG_STATE_HOME"] = str(state_dir)
            env["OMARCHY_APP_ROOT"] = str(APP_ROOT)
            env["OMARCHY_PATH"] = str(APP_ROOT)
            proc = subprocess.run([lua, str(script)], env=env, capture_output=True, text=True, timeout=15)
            require(
                proc.returncode == 0,
                f"workspaces: {name}: dirty exit {proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
            )
            print(f"PASS workspaces: {name}")


def main():
    check_modeless()
    check_workspaces()
    print("all checks passed")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        sys.exit(1)
