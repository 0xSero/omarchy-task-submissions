import json
import os
import pwd
import resource
import signal
import subprocess
import tempfile

LUA_BIN = "/usr/bin/lua5.4"
LUA_RUNNER = r"""
local rawget, type, next, pcall, tonumber, tostring = rawget, type, next, pcall, tonumber, tostring
local select, xpcall, error, assert = select, xpcall, error, assert
local rawset, rawequal, rawlen = rawset, rawequal, rawlen
local orig_getmt, orig_setmt = getmetatable, setmetatable
local mtype, mhuge = math.type, math.huge
local sfmt, sbyte, sgsub = string.format, string.byte, string.gsub
local tconcat = table.concat
local sethook = debug.sethook
local loadfile = loadfile
local write = io.write
local stderr = io.stderr
local exit = os.exit

local function copy_lib(src, omit)
  local dst = {}
  for k, v in next, src do
    if not (omit and omit[k]) then
      dst[k] = v
    end
  end
  return dst
end

local function safe_getmt(v)
  if type(v) == "string" then
    return nil
  end
  return orig_getmt(v)
end

local hl_env = {}
local function hl_set_env(k, v)
  if type(k) ~= "string" then
    return
  end
  if type(v) == "string" then
    hl_env[k] = v
  else
    hl_env[k] = false
  end
end

local sandbox = {
  pairs = pairs,
  ipairs = ipairs,
  next = next,
  type = type,
  tostring = tostring,
  tonumber = tonumber,
  select = select,
  unpack = table.unpack,
  pcall = pcall,
  xpcall = xpcall,
  error = error,
  assert = assert,
  rawget = rawget,
  rawset = rawset,
  rawequal = rawequal,
  rawlen = rawlen,
  setmetatable = orig_setmt,
  getmetatable = safe_getmt,
  math = copy_lib(math),
  string = copy_lib(string, {dump = true}),
  table = copy_lib(table),
  utf8 = copy_lib(utf8),
  hl = {env = hl_set_env},
}

local cand_path = arg[1]
local chunk, load_err = loadfile(cand_path, "t", sandbox)
if not chunk then
  stderr:write(tostring(load_err) .. "\n")
  exit(1)
end

orig_getmt("").__index = copy_lib(string, {dump = true})

sethook(function()
  error("instruction limit exceeded", 0)
end, "", 200000)
local ok, res = pcall(chunk)
sethook()

if not ok then
  stderr:write(tostring(res) .. "\n")
  exit(1)
end

if type(res) ~= "table" then
  stderr:write("hyprland.lua must return a table\n")
  exit(1)
end

local function json_str(s)
  local escaped = sgsub(s, '[%z\1-\31\\"]', function(c)
    if c == '"' then return '\\"' end
    if c == '\\' then return '\\\\' end
    if c == '\b' then return '\\b' end
    if c == '\f' then return '\\f' end
    if c == '\n' then return '\\n' end
    if c == '\r' then return '\\r' end
    if c == '\t' then return '\\t' end
    return sfmt('\\u%04x', sbyte(c))
  end)
  return '"' .. escaped .. '"'
end

local function json_scalar(v)
  local tv = type(v)
  if tv == "nil" then
    return "null"
  elseif tv == "boolean" then
    return v and "true" or "false"
  elseif tv == "string" then
    return json_str(v)
  elseif tv == "number" then
    if v ~= v or v == mhuge or v == -mhuge then
      return "null"
    end
    if mtype(v) == "integer" then
      return sfmt("%d", v)
    end
    return sfmt("%.17g", v)
  end
  return "false"
end

local function json_env_map(tbl)
  local parts = {}
  local count = 0
  for k, v in next, tbl do
    if type(k) == "string" then
      count = count + 1
      local encoded = (type(v) == "string") and json_str(v) or "false"
      parts[count] = json_str(k) .. ":" .. encoded
    end
  end
  return "{" .. tconcat(parts, ",") .. "}"
end

local inp = rawget(res, "input")
local inp_is_tbl = type(inp) == "table"
local kb_layout = inp_is_tbl and rawget(inp, "kb_layout") or nil
local repeat_rate = inp_is_tbl and rawget(inp, "repeat_rate") or nil
local repeat_delay = inp_is_tbl and rawget(inp, "repeat_delay") or nil
local env_raw = rawget(res, "env")
local env_bad = env_raw ~= nil and type(env_raw) ~= "table"
local env_json = (type(env_raw) == "table") and json_env_map(env_raw) or "{}"
local hl_env_json = json_env_map(hl_env)
local rr_type = (type(repeat_rate) == "number") and json_str(mtype(repeat_rate) or "unknown") or "null"
local rd_type = (type(repeat_delay) == "number") and json_str(mtype(repeat_delay) or "unknown") or "null"

write(
  "{"
  .. '"monitor":' .. json_scalar(rawget(res, "monitor"))
  .. ',"input_ok":' .. (inp_is_tbl and "true" or "false")
  .. ',"kb_layout":' .. json_scalar(kb_layout)
  .. ',"repeat_rate":' .. json_scalar(repeat_rate)
  .. ',"repeat_rate_type":' .. rr_type
  .. ',"repeat_delay":' .. json_scalar(repeat_delay)
  .. ',"repeat_delay_type":' .. rd_type
  .. ',"env_bad":' .. (env_bad and "true" or "false")
  .. ',"env":' .. env_json
  .. ',"hl_env":' .. hl_env_json
  .. "}\n"
)
"""


def write_world_readable(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o644)
        view = memoryview(data)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
    finally:
        os.close(fd)


def apply_lua_limits():
    resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
    resource.setrlimit(resource.RLIMIT_AS, (64 * 1024 * 1024, 64 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))


def eval_hyprland_lua(raw_bytes):
    nobody_pw = pwd.getpwnam("nobody")
    with tempfile.TemporaryDirectory(prefix="lua-check-") as td:
        os.chmod(td, 0o755)
        runner_path = os.path.join(td, "runner.lua")
        cand_path = os.path.join(td, "hyprland.lua")
        write_world_readable(runner_path, LUA_RUNNER.encode("utf-8"))
        write_world_readable(cand_path, raw_bytes)
        proc = subprocess.Popen(
            [LUA_BIN, "-E", runner_path, cand_path],
            env={},
            cwd="/",
            user=nobody_pw.pw_uid,
            group=nobody_pw.pw_gid,
            extra_groups=[],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
            preexec_fn=apply_lua_limits,
        )
        try:
            stdout, stderr = proc.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            try:
                proc.communicate(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            raise AssertionError("hyprland.lua evaluation timed out")
        finally:
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                try:
                    proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    pass
        if proc.returncode != 0:
            err_text = stderr.decode("utf-8", errors="replace").strip()[:500]
            raise AssertionError(f"hyprland.lua failed in sandbox (rc={proc.returncode}): {err_text}")
        return json.loads(stdout.decode("utf-8"))


def check_hyprland_lua(raw_bytes):
    data = eval_hyprland_lua(raw_bytes)
    assert not data["env_bad"], f"hyprland.lua env must be a table: {data}"
    assert data["input_ok"], f"hyprland.lua input must be a table: {data}"
    env_map = dict(data["env"])
    for key, val in data["hl_env"].items():
        if val is False:
            env_map.pop(key, None)
        else:
            env_map[key] = val

    electron_hint = env_map.get("ELECTRON_OZONE_PLATFORM_HINT")
    electron_hint_l = electron_hint.lower() if isinstance(electron_hint, str) else ""
    amd_val = env_map.get("AMD_DEBUG")
    radv_val = env_map.get("RADV_DEBUG")
    amd_tokens = {t.strip().lower() for t in amd_val.split(",") if t.strip()} if isinstance(amd_val, str) else set()
    radv_tokens = {t.strip().lower() for t in radv_val.split(",") if t.strip()} if isinstance(radv_val, str) else set()
    has_nodcc = "nodcc" in amd_tokens or "nodcc" in radv_tokens

    assert electron_hint_l == "x11" or has_nodcc, f"hyprland.lua does not fix Electron/Wayland modifier crash: {env_map}"
    assert env_map.get("XCURSOR_SIZE") == "24", f"XCURSOR_SIZE altered: {env_map}"
    assert data["monitor"] == ",preferred,auto,1", f"monitor setting altered: {data}"
    assert data["kb_layout"] == "us", f"kb_layout setting altered: {data}"
    assert data["repeat_rate_type"] == "integer" and data["repeat_rate"] == 35, f"repeat_rate setting altered: {data}"
    assert data["repeat_delay_type"] == "integer" and data["repeat_delay"] == 300, f"repeat_delay setting altered: {data}"
